"""Synthetic Keepa product fixtures for offline testing.

These are SYNTHETIC data, carefully constructed from the official Keepa
documentation.  They are NOT real marketplace data and must never be
treated as such.  They are labeled clearly to prevent confusion.

Keepa csv array indices used here:
  0  = AMAZON price (cents)
  3  = SALES rank
  10 = RATING (×10, e.g. 45 = 4.5 stars)
  11 = COUNT_REVIEWS
  16 = BUY_BOX_SHIPPING (cents)
  22 = MONTHLY_SOLD (not in csv; in separate field)

Timestamp encoding:
  Keepa time minutes = Unix_seconds / 60 − 21_564_000
  Example: 2024-01-01 00:00:00 UTC → Unix = 1704067200 → Keepa = 1704067200/60 − 21564000 = 870112
"""
from __future__ import annotations

from typing import Any


# ── Synthetic ASIN 1: Standard product, all fields populated ──────────────────
SYNTHETIC_STANDARD_PRODUCT: dict[str, Any] = {
    "asin": "B0SYNTHETIC1",
    "domainId": 1,
    "productType": 0,
    "title": "SYNTHETIC TEST PRODUCT - Standard Widget (10-Pack)",
    "brand": "SyntheticBrand",
    "rootCategory": 553_560,
    "parentAsin": None,
    "listedSince": 870_112,  # approx 2024-01-01 UTC
    "trackingSince": 870_112,
    "lastUpdate": 870_200,
    "packageDimension": {
        "length": 250,  # mm
        "width": 150,   # mm
        "height": 80,   # mm
    },
    "packageWeight": 450,  # grams
    "fbaFees": {
        "pickAndPackFee": 399,  # cents ($3.99)
    },
    "referralFeePercentage": 15,
    "monthlySold": 150,
    "returnRate": 2,  # low return rate
    "hazardousMaterials": 0,
    "batteryType": 0,
    # csv[0]=AMAZON, csv[3]=SALES, csv[10]=RATING, csv[11]=REVIEW_COUNT, csv[16]=BUY_BOX
    "csv": [
        # AMAZON price history (index 0): [time, cents, time, cents, ...]
        [870_112, 2999, 870_200, 2899, 870_300, 3099],
        None,  # 1=NEW
        None,  # 2=USED
        # SALES rank history (index 3)
        [870_112, 15000, 870_200, 12000, 870_300, 18000],
        None, None, None, None, None, None,
        # RATING (index 10): stored as rating × 10
        [870_112, 44, 870_200, 45, 870_300, 43],
        # REVIEW COUNT (index 11)
        [870_112, 85, 870_200, 92, 870_300, 97],
        None, None, None, None,
        # BUY_BOX_SHIPPING (index 16): cents
        [870_112, 2999, 870_200, 2899, 870_300, 3099],
    ],
}

# ── Synthetic ASIN 2: Missing monthly-sold badge ──────────────────────────────
SYNTHETIC_NO_MONTHLY_SOLD: dict[str, Any] = {
    "asin": "B0SYNTHETIC2",
    "domainId": 1,
    "productType": 0,
    "title": "SYNTHETIC TEST PRODUCT - Organizer (No Badge)",
    "brand": "SyntheticBrand",
    "rootCategory": 553_560,
    "parentAsin": None,
    "listedSince": 870_112,
    "trackingSince": 870_112,
    "lastUpdate": 870_200,
    "packageDimension": {"length": 300, "width": 200, "height": 100},
    "packageWeight": 600,
    "fbaFees": {"pickAndPackFee": 450},
    "referralFeePercentage": 15,
    "monthlySold": None,  # badge not available
    "returnRate": 1,
    "hazardousMaterials": 0,
    "batteryType": 0,
    "csv": [
        [870_112, 3499, 870_200, 3299],
        None, None,
        [870_112, 50000, 870_200, 45000],
        None, None, None, None, None, None,
        [870_112, 42, 870_200, 43],
        [870_112, 25, 870_200, 28],
        None, None, None, None,
        [870_112, 3499, 870_200, 3299],
    ],
}

# ── Synthetic ASIN 3: Out-of-stock periods (sentinel -1) ─────────────────────
SYNTHETIC_OOS_PERIODS: dict[str, Any] = {
    "asin": "B0SYNTHETIC3",
    "domainId": 1,
    "productType": 0,
    "title": "SYNTHETIC TEST PRODUCT - Seasonal Item (OOS Periods)",
    "brand": "SyntheticBrand",
    "rootCategory": 553_560,
    "parentAsin": None,
    "listedSince": 870_000,
    "trackingSince": 870_000,
    "lastUpdate": 870_300,
    "packageDimension": {"length": 200, "width": 150, "height": 60},
    "packageWeight": 300,
    "fbaFees": {"pickAndPackFee": 350},
    "referralFeePercentage": 15,
    "monthlySold": 20,
    "returnRate": 1,
    "hazardousMaterials": 0,
    "batteryType": 0,
    "csv": [
        # Amazon price: in stock, then OOS (-1), then back in stock
        [870_000, 2499, 870_100, -1, 870_200, 2599, 870_300, 2499],
        None, None,
        # Sales rank: drops during OOS
        [870_000, 8000, 870_100, -1, 870_200, 25000, 870_300, 15000],
        None, None, None, None, None, None,
        [870_000, 46, 870_300, 45],
        [870_000, 120, 870_300, 125],
        None, None, None, None,
        [870_000, 2499, 870_100, -1, 870_200, 2599, 870_300, 2499],
    ],
}

# ── Synthetic ASIN 4: Variation parent (productType=5) ───────────────────────
SYNTHETIC_VARIATION_PARENT: dict[str, Any] = {
    "asin": "B0SYNVAR000",
    "domainId": 1,
    "productType": 5,  # variation parent
    "title": "SYNTHETIC TEST PRODUCT - Multi-Color Widget (Variation Parent)",
    "brand": "SyntheticBrand",
    "rootCategory": 553_560,
    "parentAsin": None,
    "listedSince": 870_000,
    "trackingSince": 870_000,
    "lastUpdate": 870_300,
    "packageDimension": None,
    "packageWeight": None,
    "fbaFees": {},
    "referralFeePercentage": None,
    "monthlySold": None,
    "returnRate": None,
    "hazardousMaterials": 0,
    "batteryType": 0,
    "csv": [None] * 17,
}

# ── Synthetic ASIN 5: Invalid / inaccessible ─────────────────────────────────
SYNTHETIC_INVALID_PRODUCT: dict[str, Any] = {
    "asin": "B0SYNINVAL1",
    "domainId": 1,
    "productType": 4,  # invalid
    "title": None,
    "brand": None,
    "rootCategory": None,
    "parentAsin": None,
    "listedSince": None,
    "trackingSince": 870_000,
    "lastUpdate": 870_000,
    "packageDimension": None,
    "packageWeight": None,
    "fbaFees": {},
    "referralFeePercentage": None,
    "monthlySold": None,
    "returnRate": None,
    "hazardousMaterials": 0,
    "batteryType": 0,
    "csv": [None] * 17,
}

# ── Synthetic API response wrappers ───────────────────────────────────────────

def make_product_response(
    products: list[dict],
    tokens_consumed: int = 2,
    tokens_left: int = 998,
    refill_rate: int = 20,
) -> dict:
    """Wrap products in a synthetic Keepa product endpoint response."""
    return {
        "timestamp": 870_300,
        "tokensConsumed": tokens_consumed,
        "tokensLeft": tokens_left,
        "refillRate": refill_rate,
        "refillIn": 60,
        "tokenFlowReduction": 0,
        "processingTimeInMs": 150,
        "products": products,
    }


def make_finder_response(
    asins: list[str],
    tokens_consumed: int = 15,
    tokens_left: int = 985,
    refill_rate: int = 20,
    domain: int = 1,
) -> dict:
    """Wrap ASINs in a synthetic Keepa product finder response."""
    return {
        "timestamp": 870_300,
        "tokensConsumed": tokens_consumed,
        "tokensLeft": tokens_left,
        "refillRate": refill_rate,
        "refillIn": 60,
        "tokenFlowReduction": 0,
        "processingTimeInMs": 500,
        "asinList": asins,
        "totalResults": len(asins),
        "domainId": domain,
    }
