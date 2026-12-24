"""Everything you can sell: every ASIN the app knows about, checked against YOUR account.

Sources: data/asin_targets.csv (profit targets), data/auto_ungate_list.csv, and every ASIN in the
eligibility cache (past scans, mining, TA imports). Eligibility uses SP-API (free, cached 7 days).

Outputs (also shown on the Ungate Queue page):
  digests/eligible_asins.csv  — asin, brand, title, max_buy (if known), source
  keyword list for TA / store reverse searches (brand + short product name)

Usage: python scripts/eligible_report.py [--limit 4000]
"""
from __future__ import annotations

import argparse
import csv
import io
import logging
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402
from scripts.import_asins import extract_asins  # noqa: E402
from app.core.persist import load_json, save_json  # noqa: E402
from app.providers.amazon_sp.catalog import _short_query, catalog_lookup  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402

REPORT = ls.REPO / "digests" / "eligible_report.json"
DATA = ls.REPO / "data"


def _targets() -> dict[str, float]:
    p = DATA / "asin_targets.csv"
    if not p.exists():
        return {}
    out = {}
    for row in csv.DictReader(io.StringIO(p.read_text(encoding="utf-8"))):
        try:
            out[row["asin"]] = float(row["max_buy"])
        except (KeyError, ValueError):
            pass
    return out


def collect() -> dict[str, str]:
    """ASIN -> source label, in priority order."""
    src: dict[str, str] = {}
    for a in _targets():
        src.setdefault(a, "profit targets")
    p = DATA / "auto_ungate_list.csv"
    if p.exists():
        for a in extract_asins(p.read_bytes(), p.name):
            src.setdefault(a, "auto-ungate list")
    for a in load_json(ls.ELIG_CACHE, {}):
        if isinstance(a, str) and len(a) == 10:
            src.setdefault(a, "past scans")
    return src


def build(elig: dict, catalog: dict, src: dict[str, str], max_buy: dict[str, float]) -> dict:
    rows = []
    for a, e in elig.items():
        if e.status != EligibilityStatus.ELIGIBLE:
            continue
        c = catalog.get(a) or {}
        rows.append({"asin": a, "brand": c.get("brand") or "", "title": (c.get("title") or "")[:120],
                     "max_buy": max_buy.get(a, ""), "source": src.get(a, "")})
    rows.sort(key=lambda r: (r["max_buy"] == "", r["brand"].lower(), r["title"]))
    by_brand = Counter(r["brand"] for r in rows if r["brand"])
    keywords, seen = [], set()
    for r in rows:                                   # one short product query per eligible ASIN
        q = _short_query(r["brand"], r["title"], n=4)
        if q and q.lower() not in seen:
            seen.add(q.lower())
            keywords.append(q)
    return {"ts": time.time(), "checked": len(elig), "eligible": rows,
            "brands": by_brand.most_common(), "keywords": keywords,
            "gated": sum(e.status == EligibilityStatus.NOT_ELIGIBLE for e in elig.values())}


def rank(rows: list[dict]) -> list[dict]:
    """Keepa stats for eligible ASINs (~1 token each): sales, price, max buy for ~$3 profit, red flags."""
    import httpx
    key = ls.settings.keepa_api_key
    if not key or not rows:
        return []
    out = []
    for i in range(0, len(rows), 50):
        batch = rows[i:i + 50]
        r = httpx.get("https://api.keepa.com/product", params={"key": key, "domain": 1, "stats": 90,
                      "asin": ",".join(x["asin"] for x in batch)}, timeout=120).json()
        info = {x["asin"]: x for x in batch}
        for p in r.get("products") or []:
            st = p.get("stats") or {}
            cur = st.get("current") or []
            new = cur[1] if len(cur) > 1 else -1
            a90 = (st.get("avg90") or [None, None])[1]
            if not new or new <= 0:
                continue
            sell = (min(new, a90) if a90 and a90 > 0 else new) / 100
            ref = (p.get("referralFeePercentage") or 15) / 100
            fba = ((p.get("fbaFees") or {}).get("pickAndPackFee") or 500) / 100
            rank_now = cur[3] if len(cur) > 3 else None
            flags = [f for f, on in (("AMAZON SELLS", bool(cur) and (cur[0] or 0) > 0),
                                     ("HAZMAT", bool(p.get("hazardousMaterials"))),
                                     ("SLOW", rank_now in (None, -1) or (rank_now or 0) > 400_000)) if on]
            out.append({**info[p["asin"]], "monthly_sold": p.get("monthlySold") or 0, "rank": rank_now,
                        "price": round(new / 100, 2), "avg90": round(a90 / 100, 2) if a90 and a90 > 0 else None,
                        "max_buy": round((sell * (1 - ref) - fba - 0.6 - 3.0) / 1.07, 2), "flags": " ".join(flags)})
        print(f"  ranked {min(i + 50, len(rows))}/{len(rows)} | Keepa tokens left {r.get('tokensLeft')}")
    out.sort(key=lambda o: (bool(o["flags"]), -o["monthly_sold"], -(o["max_buy"] or 0)))
    return out


def run(limit: int = 4000, do_rank: bool = False) -> dict:
    src = collect()
    asins = list(src)[:limit]
    print(f"\nChecking {len(asins)} ASINs against your account "
          f"({sum(v == 'profit targets' for v in src.values())} profit targets, "
          f"{sum(v == 'auto-ungate list' for v in src.values())} auto-ungate list, "
          f"{sum(v == 'past scans' for v in src.values())} from past scans). Cached ones are instant.")
    elig = ls._eligibility_map(asins)
    ok = [a for a in asins if elig[a].status == EligibilityStatus.ELIGIBLE]
    catalog = catalog_lookup(ls.settings, ok) if ok else {}
    ls._record_brand_stats(catalog, {a: elig[a] for a in ok})
    rep = build(elig, catalog, src, _targets())
    if do_rank:
        print(f"\nRanking {len(rep['eligible'])} eligible ASINs with Keepa...")
        rep["ranked"] = rank(rep["eligible"])
        mb = {o["asin"]: o["max_buy"] for o in rep["ranked"]}
        for r in rep["eligible"]:
            if r["asin"] in mb:
                r["max_buy"] = mb[r["asin"]]
    save_json(REPORT, rep)
    out = ls.REPO / "digests" / "eligible_asins.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["asin", "brand", "title", "max_buy", "source"])
        w.writeheader()
        w.writerows(rep["eligible"])
    print(f"\nELIGIBLE: {len(rep['eligible'])} of {rep['checked']} | gated: {rep['gated']}")
    by_src = defaultdict(int)
    for r in rep["eligible"]:
        by_src[r["source"]] += 1
    print("  by source: " + ", ".join(f"{k} {v}" for k, v in by_src.items()))
    print("\nTop brands you can sell: " + ", ".join(f"{b} ({n})" for b, n in rep["brands"][:30]))
    print("\nPROFIT TARGETS YOU CAN SELL (asin | max buy | title):")
    for r in rep["eligible"]:
        if r["max_buy"] != "":
            print(f"  {r['asin']} | ${r['max_buy']:>6} | {r['title'][:70]}")
    print(f"\nREVERSE-SEARCH KEYWORDS ({len(rep['keywords'])}) — also on the Ungate Queue page:")
    for k in rep["keywords"]:
        print(f"  {k}")
    if rep.get("ranked"):
        print("\nBEST ELIGIBLE PRODUCTS (asin | sold/mo | Amazon price | 90d | MAX BUY | flags | title):")
        for o in rep["ranked"]:
            if o["max_buy"] >= 4:
                print(f"  {o['asin']} | {o['monthly_sold']:>6} | ${o['price']:>7} | ${o['avg90'] or 0:>7} | "
                      f"${o['max_buy']:>6} | {o['flags'] or 'ok':<14} | {o['title'][:55]}")
    print(f"\nSaved: {out.name} + eligible_report (dashboard)")
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=4000)
    ap.add_argument("--rank", action="store_true", help="rank eligible ASINs with Keepa (~1 token each)")
    a = ap.parse_args()
    run(a.limit, a.rank)
