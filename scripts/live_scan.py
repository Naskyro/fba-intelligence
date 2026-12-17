"""Live product scanner — Best Sellers sweep, $20-$50 RA sweet spot.

Strategy:
  1. Pull Best Sellers top ASINs for each ungated category.
     Best Sellers = guaranteed Keepa has price/rank history.
  2. Score with $20-$50 price filter and updated RA thresholds.
  3. Product Finder fills gaps for categories with no Best Sellers data.
  4. Rank by headroom (max_cogs / P) × velocity (my_30d).

Stats CSV index mapping (confirmed from live response):
  0  = AMAZON price (cents)
  1  = MARKETPLACE_NEW price (cents)  ← Buy Box proxy
  3  = COUNT_NEW (# new offers)
  4  = MARKETPLACE_NEW_FBA price (cents)
  25 = SALES_RANK
  34 = RATING (tenths)
  35 = REVIEW_COUNT
"""
from __future__ import annotations

import sys, json, time, argparse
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
cfg    = ScoringConfig(version="live-scan-v3")
scorer = Scorer(cfg)
CENT   = Decimal("0.01")

# ── 20+ ungated categories with Keepa category IDs ────────────────────────
CATEGORIES: dict[str, int] = {
    "Home & Kitchen":           1055398,
    "Kitchen & Dining":         284507,
    "Bedding":                  3732961,
    "Sports & Outdoors":        3375251,
    "Outdoor Recreation":       706814011,
    "Exercise & Fitness":       3407731,
    "Team Sports":              3400371,
    "Tools & Home Improvement": 468642,
    "Office Products":          1064954,
    "Patio, Lawn & Garden":     2972638,
    "Pet Supplies":             2619533,
    "Baby":                     165796011,
    "Toys & Games":             165793011,
    "Arts, Crafts & Sewing":    2617941011,
    "Musical Instruments":      11091801,
    "Luggage & Travel":         9479199011,
    "Automotive":               15684181,
    "Health & Household":       3760911,
    "Industrial & Scientific":  16310091,
}

# ── Price band for discovery (Product Finder fallback) ─────────────────────
PF_PRICE_MIN = 2000   # $20 in cents
PF_PRICE_MAX = 5000   # $50 in cents
PF_BSR_MIN   = 500
PF_BSR_MAX   = 300_000

# ── Known gated / restricted brands — skip these entirely ──────────────────
# These brands actively restrict new/ungated sellers. Sourcing them is wasted
# effort until you have approval. Add more as you discover them.
GATED_BRANDS: set[str] = {
    # Water bottles / drinkware
    "stanley", "yeti", "hydro flask", "hydroflask", "nalgene", "owala",
    "contigo", "klean kanteen", "swell", "s'well", "brumate", "corkcicle",
    # Apparel / footwear
    "nike", "adidas", "under armour", "new balance", "reebok", "puma",
    "jordan", "converse", "vans", "timberland", "ugg", "columbia",
    "patagonia", "north face", "the north face", "carhartt",
    # Electronics / tech
    "apple", "samsung", "sony", "bose", "beats", "jbl", "lg", "dyson",
    "fitbit", "garmin", "gopro", "nintendo", "xbox", "playstation",
    # Toys / collectibles
    "lego", "hasbro", "mattel", "barbie", "hot wheels", "funko",
    # Beauty / personal care
    "revlon", "olay", "neutrogena", "cerave", "l'oreal", "loreal",
    "maybelline", "clinique", "mac", "urban decay",
    # Luggage
    "samsonite", "tumi", "away", "briggs and riley",
    # Other commonly gated
    "kitchenaid", "vitamix", "instant pot", "cuisinart", "ninja",
    "dewalt", "milwaukee", "makita", "ridgid",
}

# Minimum FBA sellers required — 1 seller = listing is likely restricted/gated
# 3+ sellers = market is demonstrably open to third-party FBA
MIN_OPEN_FBA_SELLERS = 3


def _safe_price(val) -> Decimal | None:
    if val is None or not isinstance(val, (int, float)) or val <= 0:
        return None
    return Decimal(str(val / 100)).quantize(CENT, ROUND_HALF_UP)


def _extract_prices(stats: dict) -> dict:
    avg90 = stats.get("avg90") or []
    mn    = stats.get("min")   or []
    cur   = stats.get("current") or []

    def _idx(arr, i):
        return arr[i] if isinstance(arr, list) and i < len(arr) else None

    bb_current  = _safe_price(_idx(cur, 1))
    bb_avg_90   = _safe_price(_idx(avg90, 1))
    bb_low_90   = _safe_price(_idx(mn, 1))
    fba_current = _safe_price(_idx(cur, 4))
    fba_avg_90  = _safe_price(_idx(avg90, 4))

    if fba_current and (bb_current is None or fba_current < bb_current):
        bb_current = fba_current
    if fba_avg_90 and (bb_avg_90 is None or fba_avg_90 < bb_avg_90):
        bb_avg_90 = fba_avg_90

    # bb_is_real = there is an actual live Buy Box price, not a fallback estimate
    bb_is_real = bb_current is not None

    if bb_avg_90 is None and bb_current is not None:
        bb_avg_90 = bb_current
    if bb_low_90 is None and bb_current is not None:
        bb_low_90 = (bb_current * Decimal("0.85")).quantize(CENT, ROUND_HALF_UP)

    # Price stability: how close is the 90d low to current? 100% = rock solid
    price_stability_pct = None
    if bb_current and bb_low_90 and bb_current > 0:
        price_stability_pct = round(float(bb_low_90 / bb_current) * 100, 1)

    amazon_on = _safe_price(_idx(cur, 0)) is not None
    count_new = _idx(cur, 3) or _idx(avg90, 3) or 0
    if isinstance(count_new, float):
        count_new = int(count_new)

    return {
        "bb_current":           bb_current,
        "bb_avg_90":            bb_avg_90,
        "bb_low_90":            bb_low_90,
        "bb_is_real":           bb_is_real,
        "price_stability_pct":  price_stability_pct,
        "amazon_on_listing":    amazon_on,
        "count_new":            int(count_new),
        "review_count":         _idx(cur, 35),
        "rating_tenths":        _idx(cur, 34),
    }


def _is_gated_brand(brand: str) -> bool:
    """Return True if brand is known to be gated/restricted."""
    return brand.lower().strip() in GATED_BRANDS


def _gating_risk(brand: str, fba_count: int) -> str:
    """Estimate gating risk based on brand and seller count.

    HIGH   = known gated brand or only 1 FBA seller (restricted listing)
    MEDIUM = 2 FBA sellers (possible restriction)
    LOW    = 3+ FBA sellers (open market, multiple sellers prove access)
    """
    if _is_gated_brand(brand):
        return "HIGH"
    if fba_count < MIN_OPEN_FBA_SELLERS:
        return "MEDIUM" if fba_count == 2 else "HIGH"
    return "LOW"


def _score_product(prod: dict, cat_slug: str) -> dict | None:
    try:
        asin = (prod.get("asin") or "").strip()
        if len(asin) != 10:
            return None

        stats  = prod.get("stats") or {}
        prices = _extract_prices(stats)
        bb     = prices["bb_current"]
        bb_is_real = prices["bb_is_real"]  # False = no active Buy Box, only estimated

        # Hard reject if no active Buy Box — can't price or trend without it
        if not bb_is_real or bb is None:
            return None

        # $20-$50 hard band (slight edges: $18-$55)
        if bb < Decimal("18") or bb > Decimal("55"):
            return None

        brand = (prod.get("brand") or "").strip()

        # Hard reject known gated brands — no point surfacing them
        if _is_gated_brand(brand):
            return None

        amazon_on    = prices["amazon_on_listing"]
        amazon_share = Decimal("0.95") if amazon_on else Decimal("0.05")

        weight_g   = prod.get("packageWeight") or 0
        weight_oz  = max(weight_g * 0.035274, 4.0)

        monthly_sold = prod.get("monthlySold")
        monthly_sold_missing = (monthly_sold is None or monthly_sold < 0)

        count_new       = prices["count_new"]
        competitive_fba = max(count_new - 1, 0)

        # Require minimum open FBA sellers — 1 seller = listing likely restricted
        if count_new < MIN_OPEN_FBA_SELLERS:
            return None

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

        result  = scorer.score(snap)
        sas_url = build_sas_url(asin, sell_price=bb)
        title   = (prod.get("title") or "")[:70]

        gating = _gating_risk(brand, count_new)

        return {
            "asin":           asin,
            "title":          title,
            "brand":          brand,
            "category":       cat_slug,
            "decision":       result.decision,
            "reasons":        result.reasons,
            "P":              result.P,
            "P_stress":       result.P_stress,
            "max_cogs":       result.max_cogs,
            "my_30d":         result.my_30d,
            "suggested_qty":  result.suggested_qty,
            "competitive_fba":competitive_fba,
            "count_new":      count_new,
            "amazon_on_listing": amazon_on,
            "monthly_sold":   monthly_sold,
            "review_count":   prices["review_count"],
            "rating_tenths":  prices["rating_tenths"],
            "weight_oz":      round(weight_oz, 1),
            "sas_url":        sas_url,
            "gating_risk":          gating,
            "price_stability_pct":  prices.get("price_stability_pct"),
            "bb_avg_90":            str(prices["bb_avg_90"]) if prices["bb_avg_90"] else None,
            "bb_low_90":            str(prices["bb_low_90"]) if prices["bb_low_90"] else None,
        }
    except Exception:
        return None


def _cat_slug(name: str) -> str:
    return name.lower().replace(" ", "_").replace("&", "and").replace(",", "")


def _get_with_retry(fn, *args, retries=3, **kwargs):
    """Call fn(*args, **kwargs) with exponential backoff on 429."""
    for attempt in range(retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if "429" in str(exc) and attempt < retries - 1:
                wait = 60 * (attempt + 1)
                print(f"  [429] Rate limited — waiting {wait}s for token refill...")
                time.sleep(wait)
            else:
                raise


def run_scan(budget: int = 1000) -> list[dict]:
    ledger = BudgetLedger(total_budget=budget)
    rl     = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)

    all_asins:   list[str]      = []
    asin_to_cat: dict[str, str] = {}
    all_results: list[dict]     = []
    candidates:  list[dict]     = []

    # Discovery cost: 19 cats × 1 token (BS) + up to 19 × 10 tokens (PF) = ~209 max
    # Hard-cap discovery at 220 tokens so the bulk goes to scoring every product we find
    discovery_reserve = 220
    scoring_budget    = budget - discovery_reserve

    print(f"\nFBA Intelligence — Wide Scan ($20-$50, all {len(CATEGORIES)} categories)")
    print(f"Budget: {budget} tokens  |  Scoring reserve: {scoring_budget}")
    print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    with KeepaClient(ledger=ledger, rate_limiter=rl) as client:

        # ── Phase 1: Discovery (Best Sellers → Product Finder fallback) ───
        print(f"\n[PHASE 1] Discovery across all {len(CATEGORIES)} categories")
        for cat_name, cat_id in CATEGORIES.items():
            if ledger.available <= scoring_budget:
                print(f"  [BUDGET] Discovery cap reached, saving tokens for scoring")
                break
            try:
                resp = _get_with_retry(client.get_category, cat_id)
                slug = _cat_slug(cat_name)

                # Keepa returns categories as a dict keyed by category ID, not a list
                cats_raw = resp.get("categories") or {}
                if isinstance(cats_raw, dict):
                    cat_data = next(iter(cats_raw.values()), {})
                elif isinstance(cats_raw, list) and cats_raw:
                    cat_data = cats_raw[0]
                else:
                    cat_data = {}

                bs_obj   = cat_data.get("bestSellersList") or {}
                bs_asins = bs_obj.get("bestSellersList") or []
                new      = [a for a in bs_asins if a not in asin_to_cat][:25]
                for a in new:
                    asin_to_cat[a] = slug
                    all_asins.append(a)
                tl = resp.get("tokensLeft", "?")

                if new:
                    print(f"  {cat_name[:30]:<30} BS +{len(new):>3} ASINs | {tl} left")
                else:
                    # Best Sellers empty — use Product Finder as fallback
                    # 3s pause between PF calls so tokens refill, avoiding 429
                    if ledger.available > scoring_budget + 10:
                        sel = {
                            "categories_include": [cat_id],
                            "sort":               [["current_SALES", "asc"]],
                            "current_NEW_gte":    PF_PRICE_MIN,
                            "current_NEW_lte":    PF_PRICE_MAX,
                            "current_SALES_lte":  PF_BSR_MAX,
                            "page": 0, "perPage": 50,
                        }
                        try:
                            time.sleep(3)  # let tokens partially refill (20/min = 1 per 3s)
                            fr   = _get_with_retry(client.find_products, selection=sel)
                            more = [a for a in fr.get("asinList", []) if a not in asin_to_cat][:20]
                            for a in more:
                                asin_to_cat[a] = slug
                                all_asins.append(a)
                            tl2 = fr.get("tokensLeft", "?")
                            print(f"  {cat_name[:30]:<30} PF +{len(more):>3} ASINs | {tl2} left")
                        except Exception as pf_exc:
                            print(f"  {cat_name[:30]:<30} PF skipped: {pf_exc}")
                    else:
                        print(f"  {cat_name[:30]:<30} no BS data, budget low — skipping")

            except Exception as exc:
                print(f"  {cat_name[:30]:<30} ERROR: {exc}")

        # ── Phase 2: Score all discovered ASINs ───────────────────────────
        seen   = set()
        unique = [a for a in all_asins if not (a in seen or seen.add(a))]
        print(f"\n[PHASE 2] Scoring {len(unique)} unique ASINs | {ledger.available} tokens left")
        print("-" * 70)

        keepa_tokens_left = None  # track Keepa's real balance from API responses

        max_to_score = min(len(unique), scoring_budget)
        for i in range(0, max_to_score, 20):
            batch = unique[i:i + 20]

            # Check our internal ledger
            if ledger.available < len(batch) + 2:
                print(f"  [BUDGET] Budget ledger empty ({ledger.available}) — stopping")
                break

            # Check Keepa's real token balance from last response — stop before going negative
            if keepa_tokens_left is not None and keepa_tokens_left < 25:
                mins_to_wait = round((25 - keepa_tokens_left) / settings.keepa_plan_rate, 1)
                print(f"  [RATE LIMIT] Keepa reports only {keepa_tokens_left} tokens left — need ~{mins_to_wait} min to refill. Stopping cleanly.")
                break

            try:
                resp  = _get_with_retry(client.get_products, batch, history=False, stats=90)
                prods = resp.get("products", [])
                tl    = resp.get("tokensLeft", "?")
                keepa_tokens_left = tl if isinstance(tl, int) else None
                bc    = 0
                for prod in prods:
                    asin = (prod.get("asin") or "").strip()
                    cat  = asin_to_cat.get(asin, "home_kitchen")
                    r    = _score_product(prod, cat)
                    if r:
                        all_results.append(r)
                        if r["decision"] in ("CANDIDATE", "BUY"):
                            candidates.append(r)
                            bc += 1
                print(f"  Batch {i//20+1:>2}: {len(prods):>2} products | {bc:>2} candidates | {tl} tokens left")
            except Exception as exc:
                print(f"  Batch {i//20+1:>2}: ERROR — {exc}")

    # ── Rank candidates ────────────────────────────────────────────────────
    def _sort(r):
        mc = float(r.get("max_cogs") or 0)
        p  = float(r.get("P") or 1)
        m  = float(r.get("my_30d") or 0)
        return (-(mc / p if p > 0 else 0), -m)

    candidates.sort(key=_sort)

    print(f"\n{'='*70}")
    print(f"SCAN COMPLETE: {len(candidates)} candidates / {len(all_results)} scored / {len(unique)} discovered")
    print(f"Tokens used: {ledger.confirmed_consumed}/{budget}")

    # Category breakdown
    cat_hits: dict[str, int] = {}
    for r in candidates:
        c = r.get("category", "?")
        cat_hits[c] = cat_hits.get(c, 0) + 1
    if cat_hits:
        print("Categories: " + ", ".join(f"{c}:{n}" for c,n in sorted(cat_hits.items(), key=lambda x:-x[1])))
    print("=" * 70)

    for rank, r in enumerate(candidates[:25], 1):
        mc = r.get("max_cogs"); p = r.get("P"); m30 = r.get("my_30d")
        headroom = f"{float(mc)/float(p):.0%}" if mc and p else "n/a"
        amz  = " [AMZ]" if r.get("amazon_on_listing") else ""
        rat  = f"{r.get('rating_tenths',0)/10:.1f}*" if r.get("rating_tenths") else ""
        t    = (r["title"] or "").encode("ascii", "replace").decode("ascii")[:55]
        m30s = f"  my_30d={float(m30):.0f}" if m30 else ""
        print(f"\n#{rank} [{r['decision']}]{amz}  {r['asin']}  {r['category']}")
        print(f"   BB=${float(p):.2f}  max_cogs=${float(mc):.2f}  headroom={headroom}{m30s}")
        print(f"   FBA_sellers={r.get('count_new')}  monthly_sold={r.get('monthly_sold')}  {rat}")
        print(f"   {t}")
        print(f"   SAS: {r['sas_url']}")

    if all_results:
        passes = [r for r in all_results if r["decision"] == "PASS"]
        reason_counts: dict[str, int] = {}
        for r in passes:
            for reason in (r.get("reasons") or []):
                k = reason.split(":")[0]
                reason_counts[k] = reason_counts.get(k, 0) + 1
        if reason_counts:
            print(f"\n--- Why {len(passes)} were PASS-filtered ---")
            for k, v in sorted(reason_counts.items(), key=lambda x:-x[1])[:8]:
                print(f"  {k}: {v}")

    out = REPO / "digests" / f"scan_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({
            "candidates":        candidates,
            "all_scored":        all_results,
            "tokens_used":       ledger.confirmed_consumed,
            "categories_scanned":len(CATEGORIES),
            "asins_discovered":  len(unique),
        }, f, indent=2, default=str)
    print(f"\nSaved: {out.name}")
    return candidates


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--budget", type=int, default=500,
                   help="Keepa token budget (default 500)")
    args = p.parse_args()
    run_scan(args.budget)
