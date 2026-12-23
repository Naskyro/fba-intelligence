"""Reverse sourcing: start from real store deals, then check Amazon.

1. Google Shopping "on sale" deals (SerpApi) for brands open to this account + store brands.
2. Match each deal to an Amazon ASIN (SP-API catalog keyword search, brand + size must match).
3. Amazon eligibility for this account.
4. Keepa verification (Buy Box, rotation, IP-risk, hazmat/oversize, stability) via live_scan rules.
5. Amazon live Buy Box + exact fees; keep only deals where store price + tax <= max buy.

Writes digests/scan_<ts>_rev.json — the candidates page shows these as confirmed listings.
Usage: python scripts/reverse_source.py [--queries 15]
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import live_scan as ls  # noqa: E402
from app.providers.amazon_sp.catalog import search_catalog, store_links  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402
from app.providers.keepa.client import KeepaClient  # noqa: E402
from app.providers.keepa.rate_limiter import KeepaRateLimiter  # noqa: E402
from app.providers.keepa.token_accounting import BudgetLedger  # noqa: E402
from app.providers.sourcing.google_shopping import _matches, deals  # noqa: E402

import logging
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

S = ls.settings
TAX = Decimal(str(S.sales_tax_rate))


# Category keyword searches for the Games approval (no brand filter)
GAME_QUERIES = ["board game", "family card game", "jigsaw puzzle 1000 piece", "party game adults", "strategy board game"]
_WORD_RE = __import__("re").compile(r"[a-z0-9]+")
_STOP = {"the", "and", "for", "with", "of", "a", "an", "in", "to", "by", "new", "pack", "set"}


def _norm_brand(b: str) -> str:
    b = "".join(_WORD_RE.findall((b or "").lower()))
    return b[:-1] if b.endswith("s") else b


def _brand_ok(want: str, amazon_brand: str, amazon_title: str) -> bool:
    if not want:
        return True
    w, ab = _norm_brand(want), _norm_brand(amazon_brand)
    return bool(ab) and (w in ab or ab in w) or w in _norm_brand(amazon_title)


def _overlap(a: str, b: str) -> float:
    wa = {w for w in _WORD_RE.findall(a.lower()) if w not in _STOP and len(w) > 1}
    wb = {w for w in _WORD_RE.findall(b.lower()) if w not in _STOP and len(w) > 1}
    return len(wa & wb) / max(1, min(len(wa), len(wb)))


def _same_product(deal: dict, item: dict) -> bool:
    """Brand matches (fuzzy), sizes on the Amazon listing appear in the deal, enough shared words."""
    if not _brand_ok(deal["query_brand"], item["brand"], item["title"]):
        return False
    if not _matches(item["title"], "", deal["title"]):
        return False
    return _overlap(deal["title"], item["title"]) >= (0.6 if not deal["query_brand"] else 0.4)


def _queries(n: int) -> list[str]:
    stats = ls._load_brand_stats()
    open_b = sorted((b for b, v in stats.items() if v.get("eligible", 0) > 0 or v.get("ungate_status") == "approved"), key=lambda b: -stats[b].get("eligible", 0))
    seen, out = set(), []
    for b in open_b[:max(5, n // 2)] + GAME_QUERIES + ls.STORE_BRANDS:
        if b.lower() not in seen and b.lower() not in ("generic", "walmart", "walmart inc."):
            seen.add(b.lower())
            out.append(b)
    return out[:n]


def run(n_queries: int = 15, keepa_budget: int = 300) -> list[dict]:
    if not (S.serpapi_key and S.sp_api_configured):
        sys.exit("Needs SERPAPI_KEY and SP-API credentials.")
    print(f"\nReverse sourcing — {n_queries} deal searches | ${ls.PF_PRICE_MIN // 100}-${ls.PF_PRICE_MAX // 100} sell band")

    # 1. store deals
    store_deals = []
    for q in _queries(n_queries):
        res = deals(S.serpapi_key, q, max_price=float(ls.PF_PRICE_MAX) / 100 * 0.7)
        if res["error"]:
            print(f"  {q}: {res['error']}")
            continue
        for d in res["offers"]:
            d["query_brand"] = "" if q in GAME_QUERIES else q
        store_deals += res["offers"]
        print(f"  {q:<28} {len(res['offers']):>3} deals")
    print(f"[1] {len(store_deals)} store deals")

    # 2. match to Amazon
    matched: dict[str, dict] = {}
    for d in store_deals:
        if ls._is_multipack(d["title"]):
            continue
        for item in search_catalog(S, d["title"]):
            if item["asin"] and _same_product(d, item):
                prev = matched.get(item["asin"])
                if not prev or d["price"] < prev["deal"]["price"]:
                    matched[item["asin"]] = {"deal": d, "catalog": item}
                break
    print(f"[2] {len(matched)} deals matched to an Amazon listing")
    if not matched:
        return []

    return confirm(matched, keepa_budget, "rev")


def confirm(matched: dict, keepa_budget: int = 300, tag: str = "rev") -> list[dict]:
    """Steps 3-5: eligibility, Keepa rules, Amazon live data, real store price vs max buy."""
    # 3. eligibility
    elig = ls._eligibility_map(list(matched))
    ls._record_brand_stats({a: {"brand": m["catalog"].get("brand") or m["deal"].get("query_brand")}
                            for a, m in matched.items()}, elig)
    asins = [a for a in matched if elig[a].status == EligibilityStatus.ELIGIBLE]
    print(f"[3] eligible for your account: {len(asins)} / {len(matched)}")
    if not asins:
        return []

    # 4. Keepa verification
    results = []
    ledger = BudgetLedger(total_budget=keepa_budget)
    with KeepaClient(ledger=ledger, rate_limiter=KeepaRateLimiter(plan_rate=S.keepa_plan_rate)) as client:
        for i in range(0, len(asins), 20):
            batch = asins[i:i + 20]
            resp = client._request("product", {"asin": ",".join(batch), "domain": S.keepa_domain, "stats": 90,
                                               "history": 1, "days": 180, "buybox": 1},
                                   estimated_cost=len(batch) * ls.VERIFY_COST)
            for prod in resp.get("products") or []:
                r = ls._verify_product(prod, ls._slug_for(prod))
                d = matched.get(prod.get("asin"), {}).get("deal", {})
                st = prod.get("stats") or {}
                bb = (st.get("buyBoxPrice") or -1) / 100
                tag = f"  {prod.get('asin')}  {d.get('store', '?')} ${d.get('price', 0):.2f} -> Amazon BB "                       f"{'$%.2f' % bb if bb > 0 else 'none'} | {(prod.get('title') or '')[:45]}"
                if r:
                    results.append(r)
                    if r["decision"] not in ("CANDIDATE", "BUY"):
                        print(tag + "\n      rejected: " + "; ".join(x for x in r["reasons"] if not x.startswith("monthly_sold_est"))[:160])
                else:
                    why = ("no Buy Box" if bb <= 0 else f"outside ${ls.PF_PRICE_MIN // 100}-${ls.PF_PRICE_MAX // 100}"
                           if not (ls.PF_PRICE_MIN <= bb * 100 <= ls.PF_PRICE_MAX) else "multi-pack / gated brand")
                    print(tag + "\n      rejected: " + why)
        cands = [r for r in results if r["decision"] in ("CANDIDATE", "BUY")]
        print(f"[4] pass Keepa checks: {len(cands)} / {len(results)}")
        if cands:
            ls._check_live_offers(client, cands, ledger)
            cands = [r for r in cands if r["decision"] in ("CANDIDATE", "BUY")]

    # 5. Amazon live Buy Box + fees, then compare against the real store price
    if cands:
        ls._apply_live_amazon(cands)
        cands = [r for r in cands if r["decision"] in ("CANDIDATE", "BUY")]
    confirmed = []
    for c in [x for x in cands]:
        d0 = matched[c["asin"]]["deal"]
        print(f"  {c['asin']}  {d0['store']} ${d0['price']:.2f} -> Amazon ${float(c['P']):.2f} | max buy ${float(c['max_cogs']):.2f}")
    for c in cands:
        d = matched[c["asin"]]["deal"]
        landed = (Decimal(str(d["price"])) * (1 + TAX)).quantize(ls.CENT)
        c["source_checked"] = True
        c["eligibility"] = "ELIGIBLE"
        c["store_links"] = store_links(c["brand"], c["title"])
        if landed <= Decimal(str(c["max_cogs"])):
            c["source_found"] = {**d, "landed": float(landed)}
            profit = Decimal(str(c["P"])) - Decimal(str(c.get("all_in_fees") or 0)) - \
                Decimal(str(c.get("prep_freight") or "2.10")) - landed
            c["confirmed_profit"] = float(profit.quantize(ls.CENT))
            confirmed.append(c)
    confirmed.sort(key=lambda c: -c["confirmed_profit"])
    print(f"[5] CONFIRMED (store price + tax <= max buy): {len(confirmed)}")
    for c in confirmed:
        f = c["source_found"]
        print(f"  {c['asin']}  {f['store']} ${f['price']:.2f} -> Amazon ${float(c['P']):.2f} | "
              f"profit ${c['confirmed_profit']:.2f}/unit | {c['title'][:50]}")
        print(f"    {f['link']}")

    plan = ls._buy_plan(confirmed)
    out = ls.REPO / "digests" / f"scan_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}_{tag}.json"
    out.write_text(json.dumps({"mode": tag, "candidates": confirmed, "all_scored": results,
                               "buy_plan": plan, "deals_found": len(store_deals), "matched": len(matched)},
                              indent=2, default=str), encoding="utf-8")
    print(f"Saved: {out.name}")
    return confirmed




if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=int, default=20, help="SerpApi deal searches (1 credit each)")
    ap.add_argument("--keepa-budget", type=int, default=300)
    a = ap.parse_args()
    run(a.queries, a.keepa_budget)
