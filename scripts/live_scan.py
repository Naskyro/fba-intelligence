"""Live product scanner — Best Sellers + Product Finder with fallback pricing.

Strategy:
  1. Pull Best Sellers top-100 for each category (guaranteed Keepa data).
  2. Filter by price range, score with paper trading engine.
  3. Rank by headroom and my_30d.
  4. Amazon-on-listing products get amazon_bb_share=0.95 so scorer auto-filters
     those exceeding the 30% threshold.

Stats CSV index mapping (confirmed from live response inspection):
  0  = AMAZON price (cents)
  1  = MARKETPLACE_NEW price (cents) ← best Buy Box proxy
  3  = COUNT_NEW (# of new offers)
  4  = MARKETPLACE_NEW_FBA price (cents)
  25 = SALES_RANK
  34 = RATING (tenths)
  35 = REVIEW_COUNT
"""
from __future__ import annotations

import sys, json, argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.config.settings import get_settings
from app.providers.keepa.client import KeepaClient
from app.providers.keepa.token_accounting import BudgetLedger
from app.providers.keepa.rate_limiter import KeepaRateLimiter
from app.core.scoring.scorer import AsinSnapshot, Scorer, ScoringConfig
from app.core.scoring.fee_card import LARGE_STANDARD
from app.providers.seller_amp.links import build_sas_url

settings = get_settings()

# Scoring config
cfg = ScoringConfig(version="live-scan-v1")
scorer = Scorer(cfg)

CENT = Decimal("0.01")

# Ungated category node IDs (US)
CATEGORIES = {
    "Sports & Outdoors":        3375251,
    "Tools & Home Improvement": 468642,
    "Office Products":          1064954,
    "Home & Kitchen":           1055398,
}


def _safe_price(val) -> Decimal | None:
    if val is None or not isinstance(val, (int, float)) or val <= 0:
        return None
    return Decimal(str(val / 100)).quantize(CENT, ROUND_HALF_UP)


def _extract_prices(stats: dict) -> dict:
    avg90   = stats.get("avg90")   or []
    mn      = stats.get("min")     or []
    cur     = stats.get("current") or []

    def _idx(arr, i):
        return arr[i] if isinstance(arr, list) and i < len(arr) else None

    # NEW marketplace price (index 1) — best Buy Box proxy for RA
    bb_current = _safe_price(_idx(cur, 1))
    bb_avg_90  = _safe_price(_idx(avg90, 1))
    bb_low_90  = _safe_price(_idx(mn, 1))

    # FBA new price (index 4) — prefer when lower
    fba_current = _safe_price(_idx(cur, 4))
    fba_avg_90  = _safe_price(_idx(avg90, 4))
    if fba_current and (bb_current is None or fba_current < bb_current):
        bb_current = fba_current
    if fba_avg_90 and (bb_avg_90 is None or fba_avg_90 < bb_avg_90):
        bb_avg_90 = fba_avg_90

    # Fallbacks: use current price when history is missing (conservative)
    if bb_avg_90 is None and bb_current is not None:
        bb_avg_90 = bb_current   # no inflation check possible → pass through
    if bb_low_90 is None and bb_current is not None:
        bb_low_90 = (bb_current * Decimal("0.85")).quantize(CENT, ROUND_HALF_UP)  # assume -15% stress

    # Amazon on listing when index 0 > 0
    amazon_on_listing = _safe_price(_idx(cur, 0)) is not None

    # Count of new offers at index 3
    count_new = _idx(cur, 3) or _idx(avg90, 3) or 0
    if isinstance(count_new, float):
        count_new = int(count_new)

    return {
        "bb_current": bb_current,
        "bb_avg_90": bb_avg_90,
        "bb_low_90": bb_low_90,
        "amazon_on_listing": amazon_on_listing,
        "count_new": int(count_new),
        "review_count": _idx(cur, 35),
        "rating_tenths": _idx(cur, 34),
    }


def _category_slug(cat_id: int) -> str:
    return {
        3375251: "sports_outdoors",
        468642:  "tools_home_improvement",
        1064954: "office_products",
        2972638: "garden_outdoor",
        1055398: "home_kitchen",
        2619533: "pet_supplies",
    }.get(cat_id, "home_kitchen")


def _score_product(prod: dict, cat_slug: str) -> dict | None:
    try:
        asin = (prod.get("asin") or "").strip()
        if len(asin) != 10:
            return None

        stats  = prod.get("stats") or {}
        prices = _extract_prices(stats)
        bb     = prices["bb_current"]

        if bb is None or bb < Decimal("15") or bb > Decimal("80"):
            return None

        amazon_on = prices["amazon_on_listing"]
        # Amazon share: 0.05 for non-Amazon, 0.95 for Amazon-on-listing
        # (scorer will reject if > 30%)
        amazon_share = Decimal("0.95") if amazon_on else Decimal("0.05")

        weight_g   = prod.get("packageWeight") or 0
        weight_oz  = max(weight_g * 0.035274, 4.0)

        monthly_sold = prod.get("monthlySold")
        monthly_sold_missing = (monthly_sold is None or monthly_sold < 0)

        count_new = prices["count_new"]
        competitive_fba = max(count_new - 1, 0)

        snap = AsinSnapshot(
            asin=asin,
            taken_at=datetime.now(timezone.utc),
            size_tier=LARGE_STANDARD,
            ship_weight_oz=weight_oz,
            cubic_feet=0.1,
            category=cat_slug,
            brand=prod.get("brand") or "",
            bb_price=bb,
            bb_avg_90=prices["bb_avg_90"],
            bb_low_90=prices["bb_low_90"],
            monthly_sold=monthly_sold if not monthly_sold_missing else None,
            monthly_sold_missing=monthly_sold_missing,
            fba_offers=count_new,
            competitive_fba=competitive_fba,
            fba_offers_30d_ago=None,
            amazon_bb_share_90=amazon_share,
        )

        result    = scorer.score(snap)
        sas_url   = build_sas_url(asin, sell_price=bb)
        title     = (prod.get("title") or "")[:60]

        return {
            "asin": asin, "title": title, "brand": prod.get("brand") or "",
            "category": cat_slug, "decision": result.decision,
            "reasons": result.reasons, "P": result.P, "P_stress": result.P_stress,
            "max_cogs": result.max_cogs, "my_30d": result.my_30d,
            "suggested_qty": result.suggested_qty,
            "competitive_fba": competitive_fba, "count_new": count_new,
            "amazon_on_listing": amazon_on,
            "monthly_sold": monthly_sold, "review_count": prices["review_count"],
            "rating_tenths": prices["rating_tenths"],
            "weight_oz": round(weight_oz, 1), "sas_url": sas_url,
        }
    except Exception:
        return None


def run_scan(budget: int = 400):
    ledger     = BudgetLedger(total_budget=budget)
    rl         = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)
    candidates = []
    all_results= []
    all_asins: list[str] = []
    asin_to_cat: dict[str, str] = {}

    print(f"\nFBA Intelligence — Live Scan (Best Sellers + Product Finder)")
    print(f"Budget: {budget} tokens")
    print("=" * 70)

    with KeepaClient(ledger=ledger, rate_limiter=rl) as client:

        # ── Step 1: Best Sellers per category ─────────────────────────────
        print("\n[PHASE 1] Best Sellers discovery")
        for cat_name, cat_id in CATEGORIES.items():
            if ledger.available < 55:
                break
            try:
                resp = client.get_category(cat_id)
                # Category response has bestSellersList or similar
                cat_data = resp.get("categories", [{}])[0] if resp.get("categories") else {}
                bs_asins = cat_data.get("bestSellersList", {}).get("bestSellersList") or []

                if not bs_asins:
                    # Fall back to Product Finder without Amazon filter
                    sel = {
                        "categories_include": [cat_id],
                        "sort": [["current_SALES", "asc"]],
                        "current_NEW_gte": 1500,
                        "current_NEW_lte": 7500,
                        "current_SALES_lte": 100000,
                        "hasReviews": True,
                        "page": 0,
                        "perPage": 50,
                    }
                    fr = client.find_products(selection=sel)
                    bs_asins = fr.get("asinList", [])[:50]

                tl = resp.get("tokensLeft", ledger.available + ledger.confirmed_consumed)
                slug = _category_slug(cat_id)
                for a in bs_asins:
                    asin_to_cat[a] = slug
                    all_asins.append(a)
                print(f"  {cat_name}: {len(bs_asins)} ASINs | tokensLeft≈{tl}")
            except Exception as exc:
                print(f"  {cat_name}: ERROR — {exc}")

        # ── Step 2: Product Finder (broader, $15-$75 range) ───────────────
        print(f"\n[PHASE 2] Product Finder (broader criteria)")
        for cat_name, cat_id in list(CATEGORIES.items())[:3]:
            if ledger.available < 55:
                break
            try:
                sel = {
                    "categories_include": [cat_id],
                    "sort": [["current_SALES", "asc"]],
                    "current_NEW_gte": 1500,
                    "current_NEW_lte": 7500,
                    "current_SALES_lte": 200000,
                    "hasReviews": True,
                    "page": 0,
                    "perPage": 50,
                }
                fr = client.find_products(selection=sel)
                new_asins = [a for a in fr.get("asinList", []) if a not in asin_to_cat][:30]
                slug = _category_slug(cat_id)
                for a in new_asins:
                    asin_to_cat[a] = slug
                    all_asins.append(a)
                print(f"  {cat_name}: +{len(new_asins)} new | tokensLeft={fr.get('tokensLeft','?')}")
            except Exception as exc:
                print(f"  {cat_name}: ERROR — {exc}")

        # ── Step 3: Score all discovered ASINs ─────────────────────────────
        # Deduplicate
        seen: set[str] = set()
        unique = [a for a in all_asins if not (a in seen or seen.add(a))]
        print(f"\n[SCORE] {len(unique)} unique ASINs | budget={ledger.available} tokens left")
        print("-" * 70)

        for i in range(0, min(len(unique), 300), 20):
            batch = unique[i:i+20]
            if ledger.available < len(batch) + 2:
                print(f"  [BUDGET] Stopping — {ledger.available} tokens left")
                break
            try:
                resp = client.get_products(batch, history=False, stats=90)
                prods = resp.get("products", [])
                tl = resp.get("tokensLeft", "?")
                bc = 0
                for prod in prods:
                    asin = (prod.get("asin") or "").strip()
                    cat  = asin_to_cat.get(asin, "home_kitchen")
                    r    = _score_product(prod, cat)
                    if r:
                        all_results.append(r)
                        if r["decision"] in ("CANDIDATE", "BUY"):
                            candidates.append(r)
                            bc += 1
                print(f"  Batch {i//20+1}: {len(prods)} products | {bc} new candidates | tokensLeft={tl}")
            except Exception as exc:
                print(f"  Batch error: {exc}")

    # ── Report ─────────────────────────────────────────────────────────────
    def _sort(r):
        mc = float(r.get("max_cogs") or 0)
        p  = float(r.get("P") or 1)
        m  = float(r.get("my_30d") or 0)
        return (-(mc/p if p > 0 else 0), -m)

    candidates.sort(key=_sort)

    print(f"\n{'='*70}")
    print(f"RESULTS: {len(candidates)} CANDIDATE/BUY from {len(all_results)} scored")
    print(f"Tokens used: {ledger.confirmed_consumed}/{budget}")
    print("=" * 70)

    for rank, r in enumerate(candidates[:20], 1):
        mc = r.get("max_cogs"); p = r.get("P"); m30 = r.get("my_30d")
        headroom = f"{float(mc)/float(p):.0%}" if mc and p else "n/a"
        amz = " [AMAZON ON LISTING]" if r.get("amazon_on_listing") else ""
        rat = f"{r.get('rating_tenths',0)/10:.1f}*" if r.get("rating_tenths") else ""
        title_safe = (r['title'] or '').encode('ascii', 'replace').decode('ascii')
        print(f"\n#{rank} [{r['decision']}]{amz} {r['asin']} | {title_safe}")
        print(f"   {r['category']} | {r['weight_oz']}oz | {rat} | {r.get('review_count','?')} reviews")
        if mc and p:
            print(f"   BB=${p:.2f}  P_stress=${r.get('P_stress') or 0:.2f}  max_cogs=${mc:.2f}  headroom={headroom}")
        if m30:
            print(f"   my_30d={m30:.0f}  suggested_qty={r.get('suggested_qty')}  FBA_offers={r.get('count_new')}")
        print(f"   monthly_sold={r.get('monthly_sold')}  competitive_fba={r.get('competitive_fba')}")
        print(f"   Seller Amp: {r['sas_url']}")
        if r.get("reasons"):
            print(f"   Notes: {'; '.join(r['reasons'][:2])}")

    if all_results:
        passes = [r for r in all_results if r["decision"] == "PASS"]
        if passes:
            reason_counts: dict[str, int] = {}
            for r in passes:
                for reason in (r.get("reasons") or []):
                    k = reason.split(":")[0]
                    reason_counts[k] = reason_counts.get(k, 0) + 1
            print(f"\n--- Why {len(passes)} were filtered ---")
            for k, v in sorted(reason_counts.items(), key=lambda x: -x[1])[:8]:
                print(f"  {k}: {v}")

    out = REPO / "digests" / f"scan_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"candidates": candidates, "all_scored": all_results,
                   "tokens_used": ledger.confirmed_consumed}, f, indent=2, default=str)
    print(f"\nSaved: {out}")
    return candidates


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--budget", type=int, default=400)
    args = p.parse_args()
    run_scan(args.budget)
