"""Small-seller mining: find what newer sellers (few ratings) are selling, then keep what YOU can sell.

Idea: if several small sellers carry a product, it's usually ungated for newer accounts, sourceable
at retail, and has room for more sellers. Steps:
  A. Seed small sellers: known ones (free) + sellers on healthy listings in beginner categories.
  B. Look up seller ratings (1 token each) -> keep sellers under --max-ratings.
  C. Pull their storefronts (10 tokens each; cached 7 days and reused free on later runs).
  D. Rank every ASIN by how many small sellers carry it.
  E. Amazon eligibility for your account (SP-API, free).
  F. Keepa rules (Buy Box rotation, PL, IP, hazmat, price stability) + live offers + Amazon fees.
  G. Save: digests/small_sellers_<ts>.json, an ASIN list for TA Reverse Search, and (if SERPAPI_KEY)
     a Google Shopping check on the top passes -> confirmed ones show on the Candidates page.

Usage: python scripts/small_seller_mine.py [--budget 1200] [--max-ratings 100] [--storefronts 40]
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402
from app.core.persist import load_json, save_json  # noqa: E402
from app.providers.amazon_sp.catalog import catalog_lookup  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402
from app.providers.keepa.client import KeepaClient  # noqa: E402
from app.providers.keepa.rate_limiter import KeepaRateLimiter  # noqa: E402
from app.providers.keepa.token_accounting import BudgetLedger  # noqa: E402

S = ls.settings
STOREFRONTS = ls.REPO / "digests" / "small_seller_storefronts.json"
SMALL_IDS = ls.REPO / "digests" / "small_seller_ids.json"
SNOWBALL = ls.REPO / "digests" / "small_seller_snowball.json"   # eligible ASINs -> next run's starting points
SEED_PAGES = 4   # rotate through the first 4 pages of seed results (one page per run)
# Commonly arbitraged brands (lots of OA sellers on their listings) -> good starting points
SEED_BRANDS = ["Jellycat", "Bambu Lab", "Great Value", "Goodfellow & Co", "onn.", "Good & Gather", "Simple Truth",
               "up & up", "Mainstays", "Equate", "Hyde & EEK! Boutique", "Wondershop"]
SEED_CATEGORIES = ["Toys & Games", "Games & Accessories", "Arts, Crafts & Sewing", "Office Products",
                   "Kitchen & Dining", "Home & Kitchen", "Sports & Outdoors", "Exercise & Fitness",
                   "Outdoor Recreation", "Tools & Home Improvement", "Pet Supplies", "Patio, Lawn & Garden",
                   "Luggage & Travel", "Musical Instruments"]


VERIFY_RESERVE = 200   # tokens kept for Keepa rule checks (~65 products); everything else goes to storefronts


def _seed_selection(cat_id: int) -> dict:
    """Brand-foundation seed filters: proven arbitrage listings (50+ bought/month, 4+ offers now,
    8+ offers on average over 180 days, FBA Buy Box, Amazon not on it)."""
    return {"categories_include": [cat_id], "monthlySold_gte": 50, "current_COUNT_NEW_gte": 4,
            "avg180_COUNT_NEW_gte": 8, "buyBoxIsFBA": True, "buyBoxIsAmazon": False,
            "current_BUY_BOX_SHIPPING_gte": 500, "sort": [["monthlySold", "desc"]],
            "page": int(time.time() // 86400) % SEED_PAGES, "perPage": 50}


def _seller_selection(seller_ids: list[str]) -> dict:
    """All products these sellers offer, pre-filtered like a brand-foundation Keepa search:
    selling (rank < 250k), Amazon off the Buy Box, 3+ new offers, Buy Box inside the price band."""
    return {"sellerIds": seller_ids[:50], "current_SALES_gte": 1, "current_SALES_lte": 250_000,
            "buyBoxIsAmazon": False, "current_COUNT_NEW_gte": 3,
            "current_BUY_BOX_SHIPPING_gte": ls.PF_PRICE_MIN, "current_BUY_BOX_SHIPPING_lte": ls.PF_PRICE_MAX,
            "sort": [["current_SALES", "asc"]], "page": 0, "perPage": 500}


def _lifetime(v) -> int:
    rc = (v or {}).get("currentRatingCount") or (v or {}).get("ratingCount")
    return rc[-1] if isinstance(rc, list) and rc else (rc if isinstance(rc, int) else 10 ** 6)


def _req(client, path, params, cost):
    return ls._get_with_retry(client._request, path, {"domain": S.keepa_domain, **params}, estimated_cost=cost)


def _live_sellers(client, asins: list[str]) -> list[str]:
    out = []
    for i in range(0, len(asins), 5):
        for prod in _req(client, "product", {"asin": ",".join(asins[i:i + 5]), "stats": 1, "history": 0,
                                             "offers": 20, "only-live-offers": 1}, len(asins[i:i + 5]) * 10
                         ).get("products") or []:
            offers = prod.get("offers") or []
            out += [offers[j].get("sellerId") for j in (prod.get("liveOffersOrder") or [])
                    if j < len(offers) and not offers[j].get("isAmazon") and offers[j].get("sellerId")]
    return list(dict.fromkeys(out))


def _record_brands(asins: list[str], elig: dict, carriers: dict) -> None:
    """Approved brands -> foundation list; gated brands with an approval link -> ungate queue,
    tagged with the small sellers who carry them."""
    try:
        catalog = catalog_lookup(S, asins)
    except Exception as exc:
        print(f"  brand lookup skipped: {exc}")
        return
    ls._record_brand_stats(catalog, elig)
    stats = ls._load_brand_stats()
    for a in asins:
        b = (catalog.get(a) or {}).get("brand")
        if b and b in stats:
            stats[b]["small_sellers"] = sorted(set(stats[b].get("small_sellers") or []) | carriers.get(a, set()))[:50]
    save_json(ls.BRAND_STATS, stats)
    brands = {(catalog.get(a) or {}).get("brand") for a in asins} - {None, ""}
    open_b = sorted(b for b in brands if stats.get(b, {}).get("eligible") and not stats[b].get("gated"))
    part_b = sorted(b for b in brands if stats.get(b, {}).get("eligible") and stats[b].get("gated"))
    queue = [b for b in brands if stats.get(b, {}).get("approval_url") and not stats[b].get("eligible")]
    print(f"  brands: {len(open_b)} open (all checked products eligible) | {len(part_b)} partly open | "
          f"{len(queue)} added to the Ungate Queue")
    if open_b:
        print("  open: " + ", ".join(open_b[:25]))
    if part_b:
        print("  partly open (check each product): " + ", ".join(part_b[:25]))


def run(budget: int, max_ratings: int, n_storefronts: int, seeds_per_cat: int, max_check: int,
        skip_seeds: bool = False) -> list[dict]:
    ledger = BudgetLedger(total_budget=budget)
    now = time.time()
    fronts = {k: v for k, v in load_json(STOREFRONTS, {}).items() if now - v.get("ts", 0) < 7 * 86400}
    stats = ls._load_brand_stats()
    known_small = {sid for v in stats.values() for sid in (v.get("small_sellers") or [])} | set(load_json(SMALL_IDS, []))
    print(f"\nSmall-seller mining | budget {budget} tokens | small = under {max_ratings} ratings")
    print(f"  {len(fronts)} storefronts cached (free) | {len(known_small)} small sellers already known")

    with KeepaClient(ledger=ledger, rate_limiter=KeepaRateLimiter(plan_rate=S.keepa_plan_rate)) as client:
        # A. seed sellers from healthy listings in beginner categories
        seed_asins: list[str] = []
        for name in ([] if skip_seeds else SEED_CATEGORIES):
            if ledger.available < budget * 0.8:
                break
            try:
                try:
                    fr = ls._get_with_retry(client.find_products, selection=_seed_selection(ls.CATEGORIES[name]))
                except Exception:
                    fr = ls._get_with_retry(client.find_products, selection=ls._pf_selection(cat_id=ls.CATEGORIES[name]))
                seed_asins += (fr.get("asinList") or [])[:seeds_per_cat]
                time.sleep(3)
            except Exception as exc:
                print(f"  {name}: skipped ({exc})")
        try:
            if skip_seeds:
                raise RuntimeError("--skip-seeds: reusing saved small sellers")
            sel = {**_seed_selection(ls.CATEGORIES["Toys & Games"]), "brand": SEED_BRANDS}
            sel.pop("categories_include")
            fr = ls._get_with_retry(client.find_products, selection=sel)
            seed_asins = (fr.get("asinList") or [])[:seeds_per_cat * 6] + seed_asins
        except Exception as exc:
            print(f"  seed brands skipped ({exc})")
        snow = [a for a in load_json(SNOWBALL, []) if isinstance(a, str)][:20]
        if snow:
            print(f"  + {len(snow)} snowball listings (products you were eligible for last run)")
        seed_asins = list(dict.fromkeys(snow + seed_asins))
        sellers = _live_sellers(client, seed_asins) if seed_asins else []
        print(f"[A] {len(seed_asins)} seed listings -> {len(sellers)} sellers")

        # B. ratings -> small sellers
        print(f"    tokens left: {ledger.available}")
        new = [s for s in sellers if s not in fronts and s not in known_small][:120]
        info = {}
        for i in range(0, len(new), 20):
            if ledger.available < 20 + 300:
                break
            info.update(_req(client, "seller", {"seller": ",".join(new[i:i + 20])}, len(new[i:i + 20])).get("sellers") or {})
        small = sorted({s for s, v in info.items() if _lifetime(v) < max_ratings} | known_small)
        save_json(SMALL_IDS, small)
        print(f"[B] {len(small)} small sellers to mine")

        # C. Keepa Product Finder by seller IDs (50 sellers per search, ~10-20 tokens) -> pre-filtered products
        pf_asins: list[str] = []
        pf_ok = True
        for i in range(0, len(small), 50):
            if ledger.available < 30 + VERIFY_RESERVE:
                break
            try:
                fr = ls._get_with_retry(client.find_products, selection=_seller_selection(small[i:i + 50]))
                pf_asins += fr.get("asinList") or []
                time.sleep(3)
            except Exception as exc:
                print(f"  seller-ID search failed ({exc}) — falling back to storefronts")
                pf_ok = False
                break
        pf_asins = list(dict.fromkeys(pf_asins))
        print(f"[C1] seller-ID search: {len(pf_asins)} pre-filtered products from {len(small)} small sellers"
              f" | tokens left: {ledger.available}")

        # C2. storefronts only as a fallback (gives per-seller carrier counts)
        pulled = 0
        for sid in ([] if pf_ok and pf_asins else small):
            if sid in fronts:
                continue
            if pulled >= n_storefronts or ledger.available < 10 + VERIFY_RESERVE:
                break
            try:
                r = _req(client, "seller", {"seller": sid, "storefront": 1}, 10)
                v = (r.get("sellers") or {}).get(sid) or {}
                fronts[sid] = {"ts": now, "name": v.get("sellerName", sid), "ratings": _lifetime(v),
                               "asins": (v.get("asinList") or [])[:300]}
                pulled += 1
            except Exception as exc:
                print(f"  storefront {sid} skipped: {exc}")
        save_json(STOREFRONTS, fronts)
        print(f"[C2] {pulled} storefronts pulled now + {len(fronts) - pulled} from cache | tokens left: {ledger.available}")

        # D. rank ASINs by number of small sellers carrying them
        carriers: dict[str, set] = defaultdict(set)
        for sid, v in fronts.items():
            if v.get("ratings", 10 ** 6) < max_ratings:
                for a in v.get("asins") or []:
                    carriers[a].add(sid)
        ranked = sorted(carriers, key=lambda a: -len(carriers[a]))
        ranked = list(dict.fromkeys(pf_asins + ranked))
        recent = load_json(ls.ELIG_CACHE, {})
        fresh = [a for a in ranked if a not in recent]
        ranked = (fresh + [a for a in ranked if a in recent])[:max_check]   # unchecked first, then cached (free)
        print(f"    {len(fresh)} not checked in the last 7 days")
        for a in pf_asins:
            carriers.setdefault(a, set())
        print(f"[D] {len(set(carriers) | set(pf_asins))} products across small sellers | checking top {len(ranked)}")
        if not ranked:
            return []

        # E. eligibility
        elig = ls._eligibility_map(ranked)
        ok = [a for a in ranked if elig[a].status == EligibilityStatus.ELIGIBLE]
        print(f"[E] eligible for your account: {len(ok)} / {len(ranked)}")
        _record_brands(ranked, elig, carriers)
        save_json(SNOWBALL, list(dict.fromkeys(ok + [a for a in load_json(SNOWBALL, []) if isinstance(a, str)]))[:60])

        # F. Keepa rules
        results = []
        for i in range(0, len(ok), 20):
            batch = ok[i:i + 20]
            if ledger.available < len(batch) * ls.VERIFY_COST + 40:
                print(f"  [BUDGET] stopping with {len(ok) - i} eligible products unchecked")
                break
            for prod in _req(client, "product", {"asin": ",".join(batch), "stats": 90, "history": 1,
                                                 "days": 180, "buybox": 1}, len(batch) * ls.VERIFY_COST
                             ).get("products") or []:
                r = ls._verify_product(prod, ls._slug_for(prod))
                if r:
                    r["small_sellers"] = len(carriers[r["asin"]])
                    results.append(r)
        cands = [r for r in results if r["decision"] in ("CANDIDATE", "BUY")]
        print(f"[F] pass Keepa rules: {len(cands)} / {len(results)}")
        if cands:
            ls._check_live_offers(client, cands, ledger)
    passed_keepa = list(cands)
    cands = [r for r in cands if r["decision"] in ("CANDIDATE", "BUY")]
    if cands:
        ls._apply_live_amazon(cands)
        cands = [r for r in cands if r["decision"] in ("CANDIDATE", "BUY")]
    for r in passed_keepa:
        if r not in cands:
            print(f"  near miss {r['asin']}  Amazon ${float(r.get('P') or 0):.2f} | {(r.get('title') or '')[:45]}"
                  f"\n      failed live check: {'; '.join(r.get('reasons') or [])[:180]}")
    cands.sort(key=lambda r: (-r["small_sellers"], -float(r.get("max_cogs") or 0)))
    print(f"[G] final passes: {len(cands)}")
    for c in cands[:40]:
        print(f"  {c['asin']}  {c['small_sellers']} small sellers | Amazon ${float(c['P']):.2f} | "
              f"max buy ${float(c['max_cogs']):.2f} | {c['title'][:55]}")

    if cands and S.serpapi_key:
        print("\n[G2] Google Shopping check on top passes")
        ls._find_sources(cands)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    d = ls.REPO / "digests"
    d.mkdir(exist_ok=True)
    rows = sorted(results, key=lambda r: (r["decision"] not in ("CANDIDATE", "BUY"), -r["small_sellers"]))
    with open(d / f"ta_reverse_{ts}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ASIN"])
        w.writerows([r["asin"]] for r in rows)
    (d / f"small_sellers_{ts}.json").write_text(
        json.dumps({"candidates": cands, "eligible_checked": results}, indent=2, default=str), encoding="utf-8")
    found = [c for c in cands if c.get("source_found")]
    if found:
        (d / f"scan_{ts}_ss.json").write_text(json.dumps(
            {"mode": "small_sellers", "candidates": cands, "all_scored": results, "buy_plan": ls._buy_plan(found)},
            indent=2, default=str), encoding="utf-8")
    print(f"\nSaved: small_sellers_{ts}.json + ta_reverse_{ts}.csv ({len(rows)} ASINs for TA Reverse Search)")
    return cands


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=1200)
    ap.add_argument("--max-ratings", type=int, default=50)
    ap.add_argument("--storefronts", type=int, default=40)
    ap.add_argument("--seeds-per-cat", type=int, default=2)
    ap.add_argument("--max-check", type=int, default=1500, help="ASINs to eligibility-check (SP-API, free)")
    ap.add_argument("--skip-seeds", action="store_true", help="reuse saved small sellers, skip seed discovery")
    a = ap.parse_args()
    run(a.budget, a.max_ratings, a.storefronts, a.seeds_per_cat, a.max_check, a.skip_seeds)
