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
from app.providers.sourcing.google_shopping import find_offers
from app.providers.amazon_sp.catalog import _short_query
from app.core.persist import load_json, save_json
from app.core.sourcing.ip_risk import is_ip_risk_brand, offer_count_cliff
from app.core.sourcing.retail_brands import STORE_BRANDS, all_retail_brands, brand_group
from app.providers.amazon_sp.eligibility import EligibilityStatus, check_eligibility
from app.providers.amazon_sp.market import fee_estimates, live_offers
from app.providers.amazon_sp.catalog import catalog_lookup, store_links
import re

settings = get_settings()
STARTER = settings.scan_mode.lower() == "starter"
# Starter mode: thinner but still positive margins to build sales history (account approvals
# unlock with sales). Eligibility, live Buy Box, 3+ live FBA sellers, PL and stability checks are unchanged.
cfg    = (ScoringConfig(version="live-scan-starter", min_profit_today=Decimal("3.00"), min_roi_today=Decimal("0.15"),
                        min_profit_stressed=Decimal("1.50"), min_roi_stressed=Decimal("0.10"),
                        min_price=Decimal("12.00"), min_monthly_sold=20,
                        max_competitive_fba=20)
          if STARTER else ScoringConfig(version="live-scan-v3"))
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
    "Tools & Home Improvement": 228013,
    "Office Products":          1064954,
    "Patio, Lawn & Garden":     2972638011,
    "Pet Supplies":             2619533011,
    "Baby":                     165796011,
    "Toys & Games":             165793011,
    "Arts, Crafts & Sewing":    2617941011,
    "Musical Instruments":      11091801,
    "Luggage & Travel":         9479199011,
    "Automotive":               15684181,
    "Health & Household":       3760901,
    "Industrial & Scientific":  16310091,
    "Games & Accessories":      166220011,
}

# ── Price band for discovery (Product Finder fallback) ─────────────────────
PF_PRICE_MIN = int((min(settings.price_min, 12.0) if STARTER else settings.price_min) * 100)   # Buy Box band in cents (PRICE_MIN / PRICE_MAX)
PF_PRICE_MAX = int(settings.price_max * 100)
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


AMAZON_SELLER_ID = "ATVPDKIKX0DER"
SELLER_CACHE     = REPO / "digests" / "seller_cache.json"

# Keepa CSV indices (official CsvType enum)
I_AMAZON, I_NEW, I_SALES, I_COUNT_NEW, I_BUY_BOX = 0, 1, 3, 11, 18

# Server-side Product Finder filters — junk never reaches the scoring stage
PF_MAX_RANK          = 250_000 if STARTER else 150_000
PF_MIN_FBA_OFFERS    = 3     # 3+ FBA sellers live right now
PF_MIN_BB_WINNERS_90 = 2 if STARTER else 3     # 3+ different sellers won the Buy Box in 90 days
MAX_TOP_SELLER_SHARE = 0.85 if STARTER else 0.80
MIN_LISTING_AGE_DAYS = 180 if STARTER else 365   # brand-new listings with odd branding get pulled; avoid
FLAT_PRICE_PCT       = 2.0   # Buy Box that never moves (<2% 90d range) + few winners = private label
SMALL_SELLER_RATINGS = 50    # lifetime ratings below this = newer seller (brand foundation)
MIN_MY_UNITS_30D     = 2 if STARTER else 5     # your estimated sales/month after sharing the Buy Box  # one seller holding >80% of the Buy Box = PL / brand-controlled

BRANDS_PER_QUERY = 15  # retail brands per Product Finder call
MIN_LIVE_FBA     = 3   # live FBA sellers (excluding Amazon + brand-named sellers) — SAS flags PL below 3
OFFERS_COST      = 7   # tokens per product for the live-offers check (observed ~6.7)

DISCOVERY_COST = 12   # tokens per Product Finder call (observed ~11)
VERIFY_COST    = 3    # tokens per product with stats+buybox (observed 3)
SELLER_RESERVE = 80   # tokens held back for seller-name PL checks


def _cents(v) -> Decimal | None:
    if isinstance(v, list):          # stats.min/max entries are [keepaTime, price]
        v = v[1] if len(v) > 1 else None
    if not isinstance(v, (int, float)) or v <= 0:
        return None
    return (Decimal(str(v)) / 100).quantize(CENT, ROUND_HALF_UP)


def _at(arr, i):
    return arr[i] if isinstance(arr, list) and i < len(arr) else None


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def _is_gated_brand(brand: str) -> bool:
    return brand.lower().strip() in GATED_BRANDS


def _cat_slug(name: str) -> str:
    return name.lower().replace(" ", "_").replace("&", "and").replace(",", "")


def _get_with_retry(fn, *args, retries=3, **kwargs):
    """Call fn with backoff on 429."""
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


def _pf_selection(brands: list[str] | None = None, cat_id: int | None = None) -> dict:
    scope = {"brand": brands} if brands else {"categories_include": [cat_id]}
    return {
        **scope,
        "current_BUY_BOX_SHIPPING_gte":  PF_PRICE_MIN,
        "current_BUY_BOX_SHIPPING_lte":  PF_PRICE_MAX,
        "current_SALES_gte":             1,
        "current_SALES_lte":             PF_MAX_RANK,
        "offerCountFBA_gte":             PF_MIN_FBA_OFFERS,
        "buyBoxIsAmazon":                False,
        "buyBoxStatsSellerCount90_gte":  PF_MIN_BB_WINNERS_90,
        "sort":                          [["current_SALES", "asc"]],
        "packageQuantity_lte":           1,
        "page": 0, "perPage": 50,
    }


_CAT_BY_ID = {cid: _cat_slug(name) for name, cid in CATEGORIES.items()}


def _slug_for(prod: dict) -> str:
    for cid in [prod.get("rootCategory")] + list(prod.get("categories") or []):
        if cid in _CAT_BY_ID:
            return _CAT_BY_ID[cid]
    return "home_and_kitchen"


_DATED_RE = re.compile(r"(vitamin|supplement|gumm|protein|snack|candy|chocolate|coffee|tea[^a-z]|food|sauce|"
                       r"seasoning|sunscreen|lotion|shampoo|medicine|tablet|capsule|formula|wipes|cream|serum)", re.I)
_MELT_RE = re.compile(r"(chocolate|gummy|gummies|candle|wax|lip balm|crayon)", re.I)


def _product_flags(prod: dict) -> list[str]:
    """Hard blockers for FBA: hazmat, heat-sensitive (meltable), oversize."""
    flags = []
    if prod.get("hazardousMaterials"):
        flags.append("hazmat:needs dangerous-goods review")
    if prod.get("isHeatSensitive"):
        flags.append("meltable:heat-sensitive, FBA restricted in warm months")
    dims = sorted(d for d in (prod.get("packageLength"), prod.get("packageWidth"), prod.get("packageHeight"))
                  if isinstance(d, int) and d > 0)
    weight = prod.get("packageWeight") or 0
    if (len(dims) == 3 and (dims[2] > 457 or dims[1] > 356 or dims[0] > 203)) or weight > 9072:
        flags.append("oversize:outside standard size (18x14x8 in / 20 lb), higher fees")
    return flags


def _product_warnings(prod: dict) -> list[str]:
    """Soft warnings shown to the user — check before buying."""
    title = prod.get("title") or ""
    w = []
    if _DATED_RE.search(f" {title} "):
        w.append("Dated product: Amazon needs 90+ days of shelf life at check-in — check the expiry date.")
    if _MELT_RE.search(title) and not prod.get("isHeatSensitive"):
        w.append("May be meltable — FBA blocks meltables roughly Apr–Oct.")
    if any(k in title.lower() for k in ("aerosol", "spray", "lithium", "battery", "flammable")):
        w.append("Possible hazmat (spray/battery) — check Seller Central for a dangerous-goods requirement.")
    return w


def _verify_product(prod: dict, cat_slug: str) -> dict | None:
    """Score one product using the real Buy Box + Buy Box ownership data."""
    asin = (prod.get("asin") or "").strip()
    if len(asin) != 10:
        return None
    brand = (prod.get("brand") or "").strip()
    if not settings.sp_api_configured and _is_gated_brand(brand):
        return None
    if _is_multipack(prod.get("title") or "", prod.get("numberOfItems"), prod.get("packageQuantity")):
        return None
    hard_flags = _product_flags(prod)

    st    = prod.get("stats") or {}
    cur   = st.get("current") or []
    avg30 = st.get("avg30") or []
    avg90 = st.get("avg90") or []
    mins  = st.get("min") or []

    bb = _cents(st.get("buyBoxPrice")) or _cents(_at(cur, I_BUY_BOX))
    if bb is None:
        return None                                   # no Buy Box = unusable
    if not (PF_PRICE_MIN <= bb * 100 <= PF_PRICE_MAX):
        return None                                   # drifted outside the sell-price band
    bb_avg_90 = _cents(_at(avg90, I_BUY_BOX)) or bb
    bb_avg_30 = _cents(_at(avg30, I_BUY_BOX)) or bb_avg_90
    true_low  = _cents(_at(mins, I_BUY_BOX)) or bb
    # Stability anchor = the lower of the 30/90-day averages. The absolute 90-day
    # minimum is one data point and a single flash dip would reject a stable listing.
    bb_low_90 = min(bb_avg_30, bb_avg_90)

    shares = {sid: (v.get("percentageWon") or 0) / 100 for sid, v in (st.get("buyBoxStats") or {}).items()}
    amz    = shares.get(AMAZON_SELLER_ID, 0.0)
    third  = {k: v for k, v in shares.items() if k != AMAZON_SELLER_ID}
    top_sid, top_share = max(third.items(), key=lambda kv: kv[1]) if third else (None, 0.0)
    bb_winners = sum(1 for v in third.values() if v >= 0.05)

    count_new  = _at(cur, I_COUNT_NEW) or 0
    count_90   = _at(avg90, I_COUNT_NEW) or 0
    count_30   = _at(avg30, I_COUNT_NEW) or 0
    rank       = _at(cur, I_SALES)
    monthly    = prod.get("monthlySold")
    monthly_ok = isinstance(monthly, int) and monthly > 0
    listed = prod.get("listedSince") or prod.get("trackingSince")
    age_days = None
    if isinstance(listed, int) and listed > 0:
        keepa_now = (datetime.now(timezone.utc) - datetime(2011, 1, 1, tzinfo=timezone.utc)).total_seconds() / 60
        age_days = int((keepa_now - listed) / 1440)
    bb_max_90 = _cents(_at(st.get("max") or [], I_BUY_BOX))
    fluct_pct = round(float((bb_max_90 - true_low) / bb_avg_90) * 100, 1) if bb_max_90 and bb_avg_90 else None
    seller_trend = round((count_new - count_90) / count_90 * 100) if count_90 and count_90 > 0 and count_new > 0 else None

    weight_oz = max((prod.get("packageWeight") or 0) * 0.035274, 4.0)
    snap = AsinSnapshot(
        asin=asin, taken_at=datetime.now(timezone.utc), size_tier=LARGE_STANDARD,
        ship_weight_oz=weight_oz, cubic_feet=0.1, category=cat_slug, brand=brand,
        bb_price=bb, bb_avg_90=bb_avg_90, bb_low_90=bb_low_90,
        monthly_sold=monthly if monthly_ok else None, monthly_sold_missing=not monthly_ok,
        sales_rank=rank if isinstance(rank, int) and rank > 0 else None,
        fba_offers=count_new, competitive_fba=count_new,
        fba_offers_30d_ago=round(count_90) if count_90 else None,
        amazon_bb_share_90=Decimal(str(round(amz, 4))),
    )
    result = scorer.score(snap)

    reasons  = list(result.reasons)
    decision = result.decision
    if top_share > MAX_TOP_SELLER_SHARE:
        reasons.append(f"private_label_risk:one seller holds {top_share:.0%} of Buy Box")
        decision = "PASS"
    if float(result.my_30d or 0) < MIN_MY_UNITS_30D:
        reasons.append(f"low_velocity:your est. share {float(result.my_30d or 0):.0f}/mo<{MIN_MY_UNITS_30D}")
        decision = "PASS"
    keepa_now = (datetime.now(timezone.utc) - datetime(2011, 1, 1, tzinfo=timezone.utc)).total_seconds() / 60
    csv = prod.get("csv") or []
    cliff = offer_count_cliff(csv[I_COUNT_NEW] if len(csv) > I_COUNT_NEW else None, keepa_now)
    if cliff:
        reasons.append(f"ip_risk_offer_cliff:{cliff}")
        decision = "PASS"
    if is_ip_risk_brand(brand):
        reasons.append(f"ip_risk_brand:{brand} is reported for IP complaints")
        decision = "PASS"
    for flag in hard_flags:
        reasons.append(flag)
        decision = "PASS"
    if age_days is not None and age_days < MIN_LISTING_AGE_DAYS:
        reasons.append(f"new_listing:{age_days} days old")
        decision = "PASS"
    if fluct_pct is not None and fluct_pct < FLAT_PRICE_PCT and bb_winners < 4:
        reasons.append(f"private_label_risk:flat Buy Box ({fluct_pct}% range)")
        decision = "PASS"
    if bb_winners < PF_MIN_BB_WINNERS_90:
        reasons.append(f"low_bb_rotation:{bb_winners} sellers winning Buy Box")
        decision = "PASS"

    headroom = float(result.max_cogs / bb) if result.max_cogs and bb else 0.0
    velocity = float(result.my_30d or 0)
    rank_score = round(headroom * 100 * min(velocity / 30, 2.0) * (1 + 0.1 * min(bb_winners, 5)), 1)

    return {
        "asin": asin, "title": (prod.get("title") or "")[:90], "brand": brand,
        "category": cat_slug, "source_group": brand_group(brand), "decision": decision, "reasons": reasons,
        "P": result.P, "P_stress": result.P_stress, "max_cogs": result.max_cogs,
        "my_30d": result.my_30d, "suggested_qty": result.suggested_qty,
        "count_new": count_new, "competitive_fba": count_new,
        "amazon_on_listing": _cents(_at(cur, I_AMAZON)) is not None,
        "amazon_bb_share": round(amz * 100, 1),
        "top_seller_share": round(top_share * 100, 1), "top_seller_id": top_sid,
        "bb_winners_90": bb_winners, "bb_seller_ids": list(third.keys()),
        "seller_trend_pct": seller_trend, "offers_avg30": count_30, "offers_avg90": count_90,
        "monthly_sold": monthly if monthly_ok else None, "sales_rank": rank,
        "weight_oz": round(weight_oz, 1),
        "bb_avg_90": str(bb_avg_90), "bb_low_90": str(true_low), "bb_avg_30": str(bb_avg_30),
        "price_stability_pct": round(float(bb_low_90 / bb) * 100, 1),
        "gating_risk": "LOW" if bb_winners >= PF_MIN_BB_WINNERS_90 else "MEDIUM",
        "rank_score": rank_score,
        "warnings": _product_warnings(prod),
        "listing_age_days": age_days, "bb_fluctuation_pct": fluct_pct,
        "bb_max_90": str(bb_max_90) if bb_max_90 else None,
        "sas_url": build_sas_url(asin, sell_price=bb),
    }


def _load_seller_cache() -> dict:
    try:
        return load_json(SELLER_CACHE, {})
    except Exception:
        return {}


def _check_live_offers(client, candidates: list[dict], ledger) -> None:
    """Pull the live offer list for each candidate and apply Seller Amp's PL rule.

    Rejects when fewer than MIN_LIVE_FBA real third-party FBA sellers are live
    (Amazon and sellers whose storefront name matches the brand don't count).
    """
    cache = _load_seller_cache()
    by_asin = {c["asin"]: c for c in candidates}
    asins = list(by_asin)
    for i in range(0, len(asins), 10):
        batch = asins[i:i + 10]
        if ledger.available < len(batch) * OFFERS_COST:
            for a in asins[i:]:
                by_asin[a]["pl_warning"] = "Live seller list not checked (token budget) — verify in Seller Amp"
            break
        try:
            resp = _get_with_retry(client._request, "product",
                                   {"asin": ",".join(batch), "domain": settings.keepa_domain, "stats": 1,
                                    "history": 0, "offers": 20, "only-live-offers": 1},
                                   estimated_cost=len(batch) * OFFERS_COST)
        except Exception as exc:
            print(f"  live offers skipped: {exc}")
            break
        for prod in resp.get("products") or []:
            c = by_asin.get(prod.get("asin"))
            if not c:
                continue
            offers = prod.get("offers") or []
            live = [offers[j] for j in (prod.get("liveOffersOrder") or []) if j < len(offers)]
            c["_live_fba"] = sorted({o.get("sellerId") for o in live
                                     if o.get("isFBA") and o.get("condition") == 1 and not o.get("isAmazon")})

    need = sorted({sid for c in candidates for sid in c.get("_live_fba", []) if sid not in cache})
    for i in range(0, len(need), 100):
        chunk = need[i:i + 100]
        if ledger.available < len(chunk) + 2:
            break
        try:
            resp = _get_with_retry(client._request, "seller",
                                   {"seller": ",".join(chunk), "domain": settings.keepa_domain},
                                   estimated_cost=len(chunk))
            for sid, info in (resp.get("sellers") or {}).items():
                cache[sid] = (info or {}).get("sellerName") or ""
        except Exception as exc:
            print(f"  seller lookup skipped: {exc}")
            break
    SELLER_CACHE.parent.mkdir(exist_ok=True)
    save_json(SELLER_CACHE, cache)

    for c in candidates:
        if "_live_fba" not in c:
            continue
        b = _norm(c["brand"])
        brand_sellers, real = [], []
        for sid in c.pop("_live_fba"):
            n = _norm(cache.get(sid, ""))
            (brand_sellers if len(b) >= 3 and len(n) >= 3 and (b in n or n in b) else real).append(sid)
        c["live_fba_sellers"] = len(real)
        c["bb_seller_names"] = [cache.get(sid, "") for sid in real if cache.get(sid)]
        if brand_sellers:
            c["decision"] = "PASS"
            c["reasons"].append(f"private_label:brand sells its own listing ({cache.get(brand_sellers[0])})")
        elif len(real) < MIN_LIVE_FBA:
            c["decision"] = "PASS"
            c["reasons"].append(f"private_label:{len(real)} live third-party FBA sellers (<{MIN_LIVE_FBA})")


BRAND_STATS = REPO / "digests" / "brand_eligibility.json"
_PACK_RE = re.compile(r"(pack of [0-9]+|[0-9]+[- ]?(pack|pk)[^a-z]|[^a-z]bundle|[^a-z]kit[^a-z]|variety pack|"
                      r"combo|set of [0-9]+|[0-9]+ ?(piece|pc)s? set|value pack|multipack|multi-pack)", re.I)


_LEAD_COUNT_RE = re.compile(r"^\s*\(?[0-9]{1,3}\)?\s*(-|x|pcs?|pk|pack|count|ct)?\s+[A-Za-z]", re.I)  # "10 Panasonic", "3 - Lucas"
_COUNT_RE = re.compile(r"[^a-z0-9][0-9]{1,3}\s*(count|ct|pcs|pieces)[^a-z]", re.I)
_SIZE_RE = re.compile(r"[0-9.]+\s*(oz|fl oz|ml|lb|lbs|g)[^a-z]", re.I)


def _is_multipack(title: str, items=None, pkg=None) -> bool:
    """Stores sell single units; Amazon-built multi-packs and kits can't be sourced off the shelf."""
    for v in (items, pkg):
        if isinstance(v, int) and v > 1:
            return True
    t = f" {title} "
    if _PACK_RE.search(t) or _LEAD_COUNT_RE.search(title) or _COUNT_RE.search(t):
        return True
    return len(_SIZE_RE.findall(t)) >= 2   # "4oz Solvent ... & 1oz Oiler" = several products in one listing


def _load_brand_stats() -> dict:
    try:
        return load_json(BRAND_STATS, {})
    except Exception:
        return {}


def _gated_brands_learned(stats: dict) -> set[str]:
    """Brands where every checked product was gated for this account (3+ samples)."""
    cutoff = time.time() - ELIG_TTL_DAYS * 86400
    inv_cutoff = time.time() - 60 * 86400
    return {b for b, v in stats.items()
            if v.get("ungate_status") != "approved"
            and ((v.get("ungate_status") == "invoice" and v.get("ungate_ts", 0) > inv_cutoff)
                 or (v.get("gated", 0) >= 3 and v.get("eligible", 0) == 0 and v.get("ts", 0) > cutoff))}


_TCODE_RE = re.compile(r"transparen|serial number|serialized", re.I)


def _record_brand_stats(catalog: dict, eligibility: dict) -> dict:
    stats = _load_brand_stats()
    for a, e in eligibility.items():
        brand = (catalog.get(a) or {}).get("brand")
        if not brand:
            continue
        v = stats.setdefault(brand, {"eligible": 0, "gated": 0, "approval_url": ""})
        if v.get("ts", 0) < time.time() - ELIG_TTL_DAYS * 86400:
            v["eligible"], v["gated"] = 0, 0          # stale — recount from this scan
        v["ts"] = time.time()
        if e.status == EligibilityStatus.ELIGIBLE:
            v["eligible"] += 1
        elif e.status == EligibilityStatus.NOT_ELIGIBLE:
            v["gated"] += 1
            url = next((r.split("Request approval: ")[1] for r in e.reasons if "Request approval: " in r), "")
            if url and not v["approval_url"]:
                v["approval_url"] = url
            msg = (e.reasons or [""])[0].split(" | ")[0][:200]
            if msg:
                v["reason"] = msg
            if any(_TCODE_RE.search(r) for r in e.reasons or []):
                v["tcode"] = True
    BRAND_STATS.parent.mkdir(exist_ok=True)
    save_json(BRAND_STATS, stats)
    return stats


ELIG_CACHE = REPO / "digests" / "eligibility_cache.json"
ELIG_TTL_DAYS = 7


STORAGE_EST = Decimal("0.20")  # ~2 months standard-size storage per unit


def _apply_live_amazon(candidates: list[dict]) -> None:
    """Confirm each candidate against Amazon's live Buy Box and exact FBA fees."""
    cfg_ = scorer.cfg
    asins = [c["asin"] for c in candidates]
    offers = live_offers(settings, asins)
    for c in candidates:
        o = offers.get(c["asin"]) or {"error": "no response"}
        if o.get("error"):
            c["live_check"] = "error: " + o["error"]
            continue
        if o["bb_price"]:
            bb_now = Decimal(str(o["bb_price"]))
            peak = Decimal(str(c.get("bb_max_90") or bb_now))
            c["suggested_price"] = (min(bb_now * Decimal("1.10"), max(peak, bb_now)).quantize(CENT)
                                    if o["fbm_offers"] > o["fba_offers"] else bb_now)
        c.update({"live_fbm_offers": o["fbm_offers"]})
        c.update({"live_bb": o["bb_price"], "live_fba_offers": o["fba_offers"],
                  "live_bb_winner_is_fba": o["bb_winner_is_fba"], "live_check": "ok"})
        if not o["bb_price"]:
            c["decision"] = "PASS"; c["reasons"].append("no_live_buy_box:Amazon shows no Buy Box right now")
        elif not (PF_PRICE_MIN <= Decimal(str(o["bb_price"])) * 100 <= PF_PRICE_MAX):
            c["decision"] = "PASS"; c["reasons"].append(f"price_out_of_band:live Buy Box ${o['bb_price']}")
        elif o["bb_winner_is_amazon"]:
            c["decision"] = "PASS"; c["reasons"].append("amazon_holds_buy_box_now")
        elif o["fba_offers"] < MIN_LIVE_FBA:
            c["decision"] = "PASS"; c["reasons"].append(f"private_label:{o['fba_offers']} live FBA offers on Amazon (<{MIN_LIVE_FBA})")

    live = [c for c in candidates if c["decision"] in ("CANDIDATE", "BUY") and c.get("live_bb")]
    fees = fee_estimates(settings, {c["asin"]: c["live_bb"] for c in live})
    for c in live:
        f = fees.get(c["asin"]) or {"error": "no response"}
        if f.get("error") or not f.get("total"):
            c["fee_source"] = "estimate (Amazon fee call failed)"
            continue
        P = Decimal(str(c["live_bb"]))
        P_s = (P * cfg_.stress_pct).quantize(CENT)
        extra = cfg_.placement_est + STORAGE_EST
        all_in = f["total"] + extra + cfg_.returns_reserve_pct * P
        ref_rate = f["referral"] / P if P else Decimal("0")
        all_in_s = f["fba"] + f["closing"] + ref_rate * P_s + extra + cfg_.returns_reserve_pct * P_s
        payout_P = P - all_in - cfg_.pf
        payout_s = P_s - all_in_s - cfg_.pf
        mc = scorer._max_cogs(payout_P, payout_s)
        c.update({"P": P, "P_stress": P_s, "max_cogs": mc, "amazon_fees": f["total"],
                  "amazon_referral": f["referral"], "amazon_fba_fee": f["fba"],
                  "all_in_fees": all_in.quantize(CENT), "prep_freight": cfg_.pf,
                  "fee_source": "amazon", "sas_url": build_sas_url(c["asin"], sell_price=P)})
        if mc <= 0:
            c["decision"] = "PASS"; c["reasons"].append(f"unprofitable_at_amazon_fees:max_buy ${mc}")
            continue
        headroom = float(mc / P)
        velocity = float(c.get("my_30d") or 0)
        c["rank_score"] = round(headroom * 100 * min(velocity / 30, 2.0)
                                * (1 + 0.1 * min(c.get("bb_winners_90") or 0, 5)), 1)


STOREFRONT_CACHE = REPO / "digests" / "storefront_cache.json"


def _find_sources(candidates: list[dict]) -> None:
    """Look up real online store prices (SerpApi Google Shopping) for the top candidates."""
    tax = Decimal(str(settings.sales_tax_rate))
    for c in candidates[:settings.serpapi_max_per_scan]:
        mc = Decimal(str(c.get("max_cogs") or 0))
        if mc <= 0:
            continue
        q = _short_query(c.get("brand") or "", c.get("title") or "")
        res = find_offers(settings.serpapi_key, q, c.get("title") or "", c.get("brand") or "",
                          max_price=float(mc / (1 + tax)))
        c["source_checked"] = True
        if res["error"]:
            c["source_error"] = res["error"]
            print(f"  {c['asin']}: lookup failed — {res['error']}")
            continue
        c["source_offers"] = res["offers"]
        ok = [o for o in res["offers"] if Decimal(str(o["price"])) * (1 + tax) <= mc]
        if ok:
            best = ok[0]
            c["source_found"] = {**best, "landed": float((Decimal(str(best["price"])) * (1 + tax)).quantize(CENT))}
            print(f"  {c['asin']}: {best['store']} ${best['price']:.2f} (+tax ${c['source_found']['landed']:.2f} <= max ${mc})")
        else:
            print(f"  {c['asin']}: no matching store under ${mc / (1 + tax):.2f}")


def _buy_plan(candidates: list[dict]) -> dict:
    """Spread the inventory budget across the best candidates.

    Unit cost = max shelf price incl. sales tax (what you'd actually pay at most).
    Per product: at most MAX_SKU_SHARE of the budget and at most ~1 month of your
    expected sales (first buys are tests). Greedy by rank until the cash runs out.
    """
    budget = Decimal(str(settings.inventory_budget))
    cap = budget * Decimal(str(settings.max_sku_share))
    left, lines = budget, []
    sourced = settings.serpapi_key and any(c.get("source_checked") for c in candidates)
    for c in candidates:
        if sourced and not c.get("source_found"):
            continue
        unit = Decimal(str(c["source_found"]["landed"] if c.get("source_found") else c.get("max_cogs") or 0))
        if unit <= 0:
            continue
        month = int(Decimal(str(c.get("my_30d") or 0)))
        qty = min(int(cap // unit), max(month, 1), int(left // unit))
        if qty < 2:                                   # not worth a shipment line
            continue
        spend = (unit * qty).quantize(CENT)
        fees = c.get("all_in_fees")
        profit_unit = (Decimal(str(c["P"])) - Decimal(str(fees)) - Decimal(str(c.get("prep_freight") or "2.10")) - unit
                       if fees is not None else None)
        c.update({"plan_qty": qty, "plan_spend": spend})
        lines.append({"asin": c["asin"], "title": c["title"][:60], "qty": qty, "max_unit_cost": unit,
                      "store": (c.get("source_found") or {}).get("store"),
                      "store_link": (c.get("source_found") or {}).get("link"),
                      "spend": spend,
                      "est_profit": (profit_unit * qty).quantize(CENT) if profit_unit is not None else None})
        left -= spend
        if left < 10:
            break
    return {"budget": budget, "allocated": budget - left, "remaining": left, "lines": lines}


def _ungate_signals(client, ledger, max_brands: int = 15) -> None:
    """For gated brands in the ungate queue, open the blocked listing and count live sellers with
    <SMALL_SELLER_RATINGS lifetime ratings. Many small sellers = newer accounts got approved easily.
    Keepa cost ~10/listing + 1/seller."""
    stats = _load_brand_stats()
    now = time.time()
    todo = [(b, v) for b, v in stats.items()
            if v.get("approval_url") and v.get("gated") and not v.get("ungate_status")
            and now - v.get("signal_ts", 0) > 14 * 86400]
    todo.sort(key=lambda kv: -kv[1]["gated"])
    asin_brand = {}
    for b, v in todo:
        m = re.search(r"asin=([A-Z0-9]{10})", v["approval_url"])
        if m:
            asin_brand[m.group(1)] = b
        if len(asin_brand) >= max_brands:
            break
    if not asin_brand or ledger.available < len(asin_brand) * 10 + 150:
        return
    print(f"\n[UNGATE SIGNAL] checking small sellers on {len(asin_brand)} gated brands")
    asins = list(asin_brand)
    products = []
    for i in range(0, len(asins), 5):    # small batches: the rate limiter won't wait for 300 tokens at once
        products += _get_with_retry(client._request, "product",
                                    {"asin": ",".join(asins[i:i + 5]), "domain": settings.keepa_domain, "stats": 1,
                                     "history": 0, "offers": 20, "only-live-offers": 1},
                                    estimated_cost=len(asins[i:i + 5]) * 10).get("products") or []
    listing_sellers: dict[str, list[str]] = {}
    for prod in products:
        offers = prod.get("offers") or []
        listing_sellers[prod.get("asin")] = [offers[i].get("sellerId") for i in (prod.get("liveOffersOrder") or [])
                                             if i < len(offers) and not offers[i].get("isAmazon") and offers[i].get("sellerId")]
    all_sellers = list(dict.fromkeys(x for v in listing_sellers.values() for x in v))[:100]
    if not all_sellers or ledger.available < len(all_sellers) + 50:
        return
    info = {}
    for i in range(0, len(all_sellers), 20):
        info.update(_get_with_retry(client._request, "seller",
                                    {"seller": ",".join(all_sellers[i:i + 20]), "domain": settings.keepa_domain},
                                    estimated_cost=len(all_sellers[i:i + 20])).get("sellers") or {})

    def lifetime(v):
        rc = (v or {}).get("currentRatingCount") or (v or {}).get("ratingCount")
        return rc[-1] if isinstance(rc, list) and rc else (rc if isinstance(rc, int) else 10 ** 6)

    for asin, sids in listing_sellers.items():
        b = asin_brand.get(asin)
        if not b:
            continue
        small = [x for x in sids if lifetime(info.get(x)) < SMALL_SELLER_RATINGS]
        v = stats[b]
        v["small_sellers"] = sorted(set(v.get("small_sellers") or []) | set(small))[:50]
        v["listing_sellers"] = len(sids)
        v["signal_ts"] = now
        print(f"  {b[:28]:<28} {len(small)} small / {len(sids)} sellers")
    save_json(BRAND_STATS, stats)


def _brand_foundation(client, ledger, max_listings: int = 8, max_storefronts: int = 12,
                      per_storefront: int = 150) -> None:
    """Store-brand listings -> their small sellers -> those sellers' storefronts -> brands
    -> one SP-API eligibility probe per brand. Eligible brands are recorded in BRAND_STATS so
    discovery prioritises them. Keepa cost ~200 tokens; SP-API calls are free."""
    stats = _load_brand_stats()
    try:
        done = load_json(STOREFRONT_CACHE, {})
    except Exception:
        done = {}
    now = time.time()
    done = {k: v for k, v in done.items() if now - v < 14 * 86400}   # revisit sellers every 2 weeks

    sel = _pf_selection(brands=STORE_BRANDS)
    sel.update({"current_BUY_BOX_SHIPPING_gte": 500, "current_BUY_BOX_SHIPPING_lte": 10000})
    sel.pop("buyBoxStatsSellerCount90_gte", None)
    fr = _get_with_retry(client.find_products, selection=sel)
    listings = (fr.get("asinList") or [])[:max_listings]
    print(f"  store-brand listings: {fr.get('totalResults', 0)} | sampling {len(listings)}")
    if not listings or ledger.available < len(listings) * 10 + 150:
        return

    resp = _get_with_retry(client._request, "product",
                           {"asin": ",".join(listings), "domain": settings.keepa_domain, "stats": 1,
                            "history": 0, "offers": 20, "only-live-offers": 1},
                           estimated_cost=len(listings) * 10)
    sellers: list[str] = []
    for prod in resp.get("products") or []:
        offers = prod.get("offers") or []
        sellers += [offers[i].get("sellerId") for i in (prod.get("liveOffersOrder") or [])
                    if i < len(offers) and not offers[i].get("isAmazon")]
    sellers = [x for x in dict.fromkeys(sellers) if x and x not in done][:60]
    if not sellers:
        print("  no new sellers to check")
        return

    info = _get_with_retry(client._request, "seller",
                           {"seller": ",".join(sellers), "domain": settings.keepa_domain},
                           estimated_cost=len(sellers)).get("sellers") or {}

    def lifetime(v):
        rc = v.get("currentRatingCount") or v.get("ratingCount")
        return rc[-1] if isinstance(rc, list) and rc else (rc if isinstance(rc, int) else 10 ** 6)

    small = sorted((sid for sid, v in info.items() if lifetime(v or {}) < SMALL_SELLER_RATINGS),
                   key=lambda sid: lifetime(info[sid]))[:max_storefronts]
    print(f"  {len(sellers)} sellers checked | {len(small)} small sellers (<{SMALL_SELLER_RATINGS} ratings)")

    store_asins: list[str] = []
    sid_asins: dict[str, list[str]] = {}
    for sid in small:
        if ledger.available < 12 + 100:
            break
        try:
            r = _get_with_retry(client._request, "seller",
                                {"seller": sid, "domain": settings.keepa_domain, "storefront": 1}, estimated_cost=10)
            lst = ((r.get("sellers") or {}).get(sid) or {}).get("asinList") or []
            store_asins += lst[:per_storefront]
            sid_asins[sid] = lst[:per_storefront]
            done[sid] = now
            print(f"    {(info[sid] or {}).get('sellerName', sid)[:28]:<28} {lifetime(info[sid]):>3} ratings | {len(lst)} products")
        except Exception as exc:
            print(f"    storefront {sid} skipped: {exc}")
    STOREFRONT_CACHE.parent.mkdir(exist_ok=True)
    save_json(STOREFRONT_CACHE, done)
    store_asins = list(dict.fromkeys(store_asins))
    if not store_asins:
        return

    catalog = catalog_lookup(settings, store_asins)
    probe: dict[str, str] = {}
    for a in store_asins:
        c = catalog.get(a) or {}
        b = c.get("brand")
        if not b or b in probe or b.lower() in ("generic", "unbranded"):
            continue
        known = stats.get(b)
        if known and known.get("ts", 0) > now - ELIG_TTL_DAYS * 86400:
            continue
        if _is_multipack(c.get("title", ""), None, c.get("package_quantity")):
            continue
        probe[b] = a
    print(f"  {len(store_asins)} storefront products -> {len(probe)} new brands to probe")
    elig = _eligibility_map(list(probe.values()))
    _record_brand_stats(catalog, elig)

    # Easy-ungate signal: how many small (<50 ratings) sellers carry each brand
    stats = _load_brand_stats()
    for sid, lst in sid_asins.items():
        for b in {(catalog.get(a) or {}).get("brand") for a in lst} - {None, ""}:
            v = stats.setdefault(b, {"eligible": 0, "gated": 0, "approval_url": ""})
            sellers = set(v.get("small_sellers") or [])
            sellers.add(sid)
            v["small_sellers"] = sorted(sellers)[:50]
    for b, a in probe.items():
        e = elig.get(a)
        if e and e.status == EligibilityStatus.NOT_ELIGIBLE and not stats.get(b, {}).get("approval_url"):
            url = next((r.split("Request approval: ")[1] for r in e.reasons if "Request approval: " in r), "")
            if url:
                stats[b]["approval_url"] = url
    save_json(BRAND_STATS, stats)
    opened = sorted(b for b, a in probe.items() if elig[a].status == EligibilityStatus.ELIGIBLE)
    print(f"  brands open for your account: {len(opened)}" + (f" -> {', '.join(opened[:20])}" if opened else ""))


def _eligibility_map(asins: list[str]) -> dict:
    """SP-API listing restrictions for each ASIN, cached for ELIG_TTL_DAYS."""
    from app.providers.amazon_sp.eligibility import EligibilityResult

    try:
        cache = load_json(ELIG_CACHE, {})
    except Exception:
        cache = {}
    now = time.time()
    out, checked = {}, 0
    for a in asins:
        hit = cache.get(a)
        if hit and now - hit["ts"] < ELIG_TTL_DAYS * 86400:
            out[a] = EligibilityResult(a, EligibilityStatus(hit["status"]), hit["reasons"], [], True, None)
            continue
        r = check_eligibility(a, settings.sp_api_marketplace_id)
        out[a] = r
        checked += 1
        if r.status != EligibilityStatus.ERROR:
            cache[a] = {"status": r.status.value, "reasons": r.reasons, "ts": now}
        time.sleep(0.22)  # SP-API restrictions rate limit: 5 req/s
        if checked % 100 == 0:
            print(f"  ...{checked} checked")
    ELIG_CACHE.parent.mkdir(exist_ok=True)
    save_json(ELIG_CACHE, cache)
    return out


def run_scan(budget: int = 1000) -> list[dict]:
    ledger = BudgetLedger(total_budget=budget)
    rl     = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)

    stats         = _load_brand_stats()
    learned_gated = _gated_brands_learned(stats)
    open_brands   = sorted((b for b, v in stats.items() if v.get("eligible", 0) > 0 or v.get("ungate_status") == "approved"),
                           key=lambda b: -stats[b].get("eligible", 0))
    if open_brands:
        print(f"Prioritising {len(open_brands)} brands confirmed eligible for your account")
    seen_b: set[str] = set()
    brands = [b for b in open_brands + all_retail_brands()
              if b not in learned_gated and not (b.lower() in seen_b or seen_b.add(b.lower()))]
    seen_b_all = set(brands)
    if learned_gated:
        print(f"Skipping {len(learned_gated)} brands already known to be gated for your account")
    groups        = [brands[i:i + BRANDS_PER_QUERY] for i in range(0, len(brands), BRANDS_PER_QUERY)]
    verify_budget = budget - len(groups) * DISCOVERY_COST - SELLER_RESERVE
    per_group     = max(5, int(verify_budget * 0.6) // VERIFY_COST // len(groups))

    print(f"\nFBA Intelligence — Scan (${PF_PRICE_MIN // 100}-${PF_PRICE_MAX // 100}, {len(brands)} brands + {len(CATEGORIES)} categories)")
    print(f"Budget: {budget} tokens | up to {per_group} products per brand group")
    print(f"Mode: {settings.scan_mode.upper()} | ${PF_PRICE_MIN//100}-${PF_PRICE_MAX//100} | min ROI {cfg.min_roi_today:.0%}, min profit ${cfg.min_profit_today}")
    print(f"Filters: real Buy Box, {PF_MIN_FBA_OFFERS}+ FBA sellers, {PF_MIN_BB_WINNERS_90}+ Buy Box winners, Amazon not holding BB")
    print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    asin_to_cat: dict[str, str] = {}
    all_results: list[dict] = []
    keepa_left = None

    with KeepaClient(ledger=ledger, rate_limiter=rl) as client:
        if settings.sp_api_configured:
            print("\n[PHASE 0] Brand foundation: store brands -> small sellers -> their brands")
            try:
                _brand_foundation(client, ledger)
                _ungate_signals(client, ledger)
            except Exception as exc:
                print(f"  brand foundation skipped: {exc}")
            stats = _load_brand_stats()
            learned_gated = _gated_brands_learned(stats)
            fresh_open = [b for b, v in stats.items() if v.get("eligible", 0) > 0 and b not in seen_b_all]
            if fresh_open:
                brands = fresh_open + [b for b in brands if b not in learned_gated]
                groups = [brands[i:i + BRANDS_PER_QUERY] for i in range(0, len(brands), BRANDS_PER_QUERY)]
                print(f"  discovery now leads with {len(fresh_open)} newly confirmed brands")
        print("\n[PHASE 1] Discovery by retail brand")
        for gi, group in enumerate(groups, 1):
            if keepa_left is not None and keepa_left < DISCOVERY_COST + 5:
                print(f"  [RATE LIMIT] Keepa has {keepa_left} tokens — stopping discovery")
                break
            label = f"{group[0]} … {group[-1]}"[:34]
            try:
                found = []
                pages = 2 if settings.sp_api_configured else 1
                for page in range(pages):
                    sel = _pf_selection(group)
                    sel["page"] = page
                    fr = _get_with_retry(client.find_products, selection=sel)
                    keepa_left = fr.get("tokensLeft", keepa_left)
                    found += fr.get("asinList") or []
                    if len(fr.get("asinList") or []) < 50:
                        break
                take = 100 if settings.sp_api_configured else per_group
                new = [a for a in found if a not in asin_to_cat][:take]
                for a in new:
                    asin_to_cat[a] = ""
                print(f"  {label:<34} {fr.get('totalResults', 0):>5} match | taking {len(new):>2} | {keepa_left} left")
                time.sleep(1)
            except Exception as exc:
                print(f"  {label:<34} ERROR: {exc}")

        # Category sweep: finds brands outside the list; Amazon eligibility decides what's sellable
        if settings.sp_api_configured:
            print("\n[PHASE 1] Discovery by category")
            for cat_name, cat_id in CATEGORIES.items():
                if keepa_left is not None and keepa_left < DISCOVERY_COST + 250:
                    print(f"  [BUDGET] Keeping {keepa_left} tokens for verification — stopping category sweep")
                    break
                try:
                    fr = _get_with_retry(client.find_products, selection=_pf_selection(cat_id=cat_id))
                    keepa_left = fr.get("tokensLeft", keepa_left)
                    new = [a for a in (fr.get("asinList") or []) if a not in asin_to_cat]
                    for a in new:
                        asin_to_cat[a] = ""
                    print(f"  {cat_name[:34]:<34} {fr.get('totalResults', 0):>5} match | new {len(new):>2} | {keepa_left} left")
                    time.sleep(1)
                except Exception as exc:
                    print(f"  {cat_name[:34]:<34} ERROR: {exc}")

        asins = list(asin_to_cat)
        eligibility: dict[str, object] = {}
        catalog: dict[str, dict] = {}
        if settings.sp_api_configured and asins:
            print(f"\n[PHASE 1a] Amazon catalog lookup on {len(asins)} products (brand, pack size, UPC)")
            catalog = catalog_lookup(settings, asins)
            packs = [a for a in asins if _is_multipack((catalog.get(a) or {}).get("title", ""),
                                                       None, (catalog.get(a) or {}).get("package_quantity"))]
            gated_b = [a for a in asins if (catalog.get(a) or {}).get("brand") in learned_gated]
            asins = [a for a in asins if a not in set(packs) | set(gated_b)]
            print(f"  dropped {len(packs)} multi-packs/bundles, {len(gated_b)} from known-gated brands | {len(asins)} left")
        if settings.sp_api_configured and asins:
            print(f"\n[PHASE 1b] Amazon eligibility for your account on {len(asins)} products (no Keepa tokens)")
            eligibility = _eligibility_map(asins)
            brand_stats = _record_brand_stats(catalog, eligibility)
            ok = [a for a in asins if eligibility[a].status == EligibilityStatus.ELIGIBLE]
            unk = [a for a in asins if eligibility[a].status == EligibilityStatus.ERROR]
            print(f"  eligible: {len(ok)} | gated: {len(asins) - len(ok) - len(unk)} | check failed: {len(unk)}")
            if unk:
                print(f"  first failure: {eligibility[unk[0]].reasons[0][:160]}")
            asins = ok
            if not ok:
                print("  Your account isn't approved for any of these yet. See 'gated' list in the scan file —"
                      " request approval for the brands you want in Seller Central.")
        print(f"\n[PHASE 2] Verifying {len(asins)} products (Buy Box ownership, price history)")
        for i in range(0, len(asins), 20):
            batch = asins[i:i + 20]
            cost  = len(batch) * VERIFY_COST
            if ledger.available < cost + SELLER_RESERVE + 10 * OFFERS_COST:
                print(f"  [BUDGET] {ledger.available} tokens left — stopping")
                break
            if keepa_left is not None and keepa_left < cost:
                print(f"  [RATE LIMIT] Keepa has {keepa_left} tokens — stopping cleanly")
                break
            try:
                resp = _get_with_retry(client._request, "product",
                                       {"asin": ",".join(batch), "domain": settings.keepa_domain,
                                        "stats": 90, "history": 1, "days": 180, "buybox": 1},
                                       estimated_cost=cost)
                keepa_left = resp.get("tokensLeft", keepa_left)
                found = 0
                for prod in resp.get("products") or []:
                    r = _verify_product(prod, _slug_for(prod))
                    if r:
                        all_results.append(r)
                        found += r["decision"] in ("CANDIDATE", "BUY")
                print(f"  Batch {i // 20 + 1:>2}: {len(batch):>2} products | {found:>2} pass | {keepa_left} left")
            except Exception as exc:
                print(f"  Batch {i // 20 + 1:>2}: ERROR — {exc}")

        candidates = [r for r in all_results if r["decision"] in ("CANDIDATE", "BUY")]
        if candidates:
            print(f"\n[PHASE 3] Live seller check on {len(candidates)} candidates")
            _check_live_offers(client, candidates, ledger)
            candidates = [r for r in candidates if r["decision"] in ("CANDIDATE", "BUY")]

    for c in candidates:
        e = eligibility.get(c["asin"]) if settings.sp_api_configured else None
        c["eligibility"] = e.status.value if e else "UNVERIFIED"
        cat = catalog.get(c["asin"]) or {}
        c["upc"], c["model"] = cat.get("upc", ""), cat.get("model", "")
        c["store_links"] = store_links(c["brand"], cat.get("title") or c["title"], c["model"], c["upc"])

    if candidates and settings.sp_api_configured:
        print(f"\n[PHASE 4] Live Buy Box + exact FBA fees from Amazon on {len(candidates)} candidates")
        _apply_live_amazon(candidates)
        errs = [c for c in candidates if str(c.get("live_check", "")).startswith("error")]
        if errs:
            print(f"  live check failed on {len(errs)}: {errs[0]['live_check'][:160]}")
        candidates = [r for r in candidates if r["decision"] in ("CANDIDATE", "BUY")]
        print(f"  {len(candidates)} still pass with Amazon's live data")

    candidates.sort(key=lambda r: -r["rank_score"])
    if candidates and settings.serpapi_key:
        print(f"\n[PHASE 5] Real store prices (Google Shopping) for top {min(len(candidates), settings.serpapi_max_per_scan)}")
        _find_sources(candidates)
        candidates.sort(key=lambda r: (not r.get("source_found"), -r["rank_score"]))
    plan = _buy_plan(candidates)

    print(f"\n{'=' * 70}")
    print(f"SCAN COMPLETE: {len(candidates)} candidates / {len(all_results)} verified / {len(asin_to_cat)} discovered")
    print(f"Tokens used: {ledger.confirmed_consumed}/{budget}")
    print("=" * 70)
    for n, r in enumerate(candidates[:25], 1):
        t = (r["title"] or "").encode("ascii", "replace").decode("ascii")[:60]
        trend = f"{r['seller_trend_pct']:+d}%" if r["seller_trend_pct"] is not None else "n/a"
        print(f"\n#{n} score={r['rank_score']}  {r['asin']}  {r['category']}")
        print(f"   {t}")
        print(f"   fees={r.get('fee_source', 'estimate')}  BB=${float(r['P']):.2f}  max_buy=${float(r['max_cogs']):.2f}  est_sales/mo={float(r['my_30d'] or 0):.0f}")
        print(f"   eligibility={r.get('eligibility', 'UNVERIFIED')}  live FBA sellers={r.get('live_fba_sellers', '?')}  BB winners(90d)={r['bb_winners_90']}  top seller={r['top_seller_share']}%  Amazon={r['amazon_bb_share']}%  offers trend={trend}")
        if r.get("pl_warning"):
            print(f"   WARNING: {r['pl_warning']}")
        print(f"   SAS: {r['sas_url']}")

    passes = [r for r in all_results if r["decision"] == "PASS"]
    counts: dict[str, int] = {}
    for r in passes:
        for reason in r["reasons"]:
            k = reason.split(":")[0]
            if not k.startswith("monthly_sold_estimated"):
                counts[k] = counts.get(k, 0) + 1
    if counts:
        print(f"\n--- Why {len(passes)} were rejected ---")
        for k, v in sorted(counts.items(), key=lambda x: -x[1])[:10]:
            print(f"  {k}: {v}")

    if plan["lines"]:
        print(f"\n--- Buy plan: ${plan['budget']:.0f} budget, max {settings.max_sku_share:.0%} per product ---")
        for ln in plan["lines"]:
            print(f"  {ln['qty']:>3} x {ln['asin']}  {('@ ' + ln['store']) if ln.get('store') else 'up to'} ${ln['max_unit_cost']:.2f}/unit = ${ln['spend']:.2f}"
                  f"  (est. profit {'$' + format(ln['est_profit'], '.2f') if ln['est_profit'] is not None else 'n/a'})"
                  f"  {ln['title'][:40]}")
        print(f"  allocated ${plan['allocated']:.2f} | unspent ${plan['remaining']:.2f}")
        if len(plan["lines"]) < 3:
            print("  NOTE: fewer than 3 products — spreading $ across more SKUs lowers risk; consider waiting for more candidates.")

    stats = _load_brand_stats()
    top_gated = sorted(((b, v) for b, v in stats.items() if v.get("gated") and not v.get("eligible")),
                       key=lambda kv: -kv[1]["gated"])[:15]
    if top_gated:
        print("\n--- Brands to request approval for (most products blocked) ---")
        for b, v in top_gated:
            print(f"  {b:<24} {v['gated']:>3} products  {v.get('approval_url', '')}")

    out = REPO / "digests" / f"scan_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "candidates": candidates, "all_scored": all_results,
        "tokens_used": ledger.confirmed_consumed, "brands_scanned": len(brands),
        "asins_discovered": len(asin_to_cat),
        "buy_plan": plan,
        "brands_to_request": [{"brand": b, **v} for b, v in top_gated],
        "gated": [{"asin": a, "reasons": e.reasons} for a, e in eligibility.items()
                  if e.status == EligibilityStatus.NOT_ELIGIBLE],
    }, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved: {out.name}")
    return candidates


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--budget", type=int, default=1000, help="Keepa token budget (default 1000)")
    run_scan(p.parse_args().budget)
