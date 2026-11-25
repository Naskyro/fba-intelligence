"""Keepa API response parsers.

Parsing rules
-------------
- Keepa timestamps use Keepa Time minutes.
  Conversion: (keepa_time + 21_564_000) * 60 = Unix seconds UTC.
- Prices are integers in cents (smallest currency unit).
  -1 means no offer / out of stock — NOT zero.
- History arrays are paired: [time0, value0, time1, value1, ...]
- monthlySold: missing field or null means NOT AVAILABLE (not zero).
  Zero means the badge showed 0.
- returnRate: 0=unavailable, 1=average, 2=low, 3=high.
- productType: 0=standard, 1=downloadable, 2=ebook,
  3=inaccessible, 4=invalid, 5=variation_parent.

All parsers accept raw dict data and return typed Python objects.
No live API calls are made here.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional


KEEPA_EPOCH_OFFSET = 21_564_000  # minutes
"""Add to Keepa time (minutes) to get minutes since Unix epoch."""


def keepa_time_to_utc(keepa_minutes: int) -> datetime:
    """Convert Keepa time minutes to UTC datetime."""
    unix_seconds = (keepa_minutes + KEEPA_EPOCH_OFFSET) * 60
    return datetime.fromtimestamp(unix_seconds, tz=timezone.utc)


def utc_to_keepa_time(dt: datetime) -> int:
    """Convert UTC datetime to Keepa time minutes."""
    unix_seconds = dt.timestamp()
    return int(unix_seconds / 60) - KEEPA_EPOCH_OFFSET


SENTINEL_MISSING = -1
"""Keepa sentinel: no offer / out of stock."""

SENTINEL_SALES_RANK_NO_RANK = -1
SENTINEL_SALES_RANK_NO_CATEGORY = -2


@dataclass(frozen=True)
class HistoryPoint:
    """A single data point from a Keepa history array."""
    keepa_time: int
    event_utc: datetime
    value: Optional[int]
    """None when the sentinel -1 was present (no offer / missing)."""
    is_missing: bool


def parse_history_array(raw: list[int]) -> list[HistoryPoint]:
    """Parse a Keepa history array [time0, val0, time1, val1, ...].

    Returns one HistoryPoint per pair. The sentinel value -1 is preserved
    as is_missing=True with value=None. Zero is NOT treated as missing.
    """
    if not raw or len(raw) % 2 != 0:
        return []
    points = []
    for i in range(0, len(raw), 2):
        kt = raw[i]
        val = raw[i + 1]
        is_missing = val == SENTINEL_MISSING
        points.append(HistoryPoint(
            keepa_time=kt,
            event_utc=keepa_time_to_utc(kt),
            value=None if is_missing else val,
            is_missing=is_missing,
        ))
    return points


@dataclass(frozen=True)
class ParsedProduct:
    """Normalized product fields extracted from a Keepa product object."""
    asin: str
    marketplace: int
    """Keepa domain ID (1=US, 3=DE, 2=GB, etc.)."""
    product_type: int
    title: Optional[str]
    brand: Optional[str]
    root_category: Optional[int]
    parent_asin: Optional[str]
    is_variation_parent: bool

    # Timestamps
    listing_created_keepa: Optional[int]
    listing_created_utc: Optional[datetime]
    tracking_since_keepa: Optional[int]
    tracking_since_utc: Optional[datetime]
    last_update_keepa: Optional[int]
    last_update_utc: Optional[datetime]

    # Dimensions (Keepa units: mm and grams)
    package_length_mm: Optional[int]
    package_width_mm: Optional[int]
    package_height_mm: Optional[int]
    package_weight_g: Optional[int]

    # Fees (cents)
    fba_pick_pack_fee_cents: Optional[int]
    referral_fee_percent: Optional[int]

    # Demand
    monthly_sold: Optional[int]
    """None = not available. 0 = badge showed 0."""
    monthly_sold_is_missing: bool

    # Risk
    return_rate_flag: Optional[int]
    """0=unavailable/average, 1=average, 2=low, 3=high."""
    is_hazardous: Optional[bool]
    has_battery: Optional[bool]

    # Histories
    price_amazon_history: list[HistoryPoint]
    price_buybox_history: list[HistoryPoint]
    sales_rank_history: list[HistoryPoint]
    review_count_history: list[HistoryPoint]
    rating_history: list[HistoryPoint]
    monthly_sold_history: list[HistoryPoint]

    # Raw extras (fields not individually parsed)
    extras: dict[str, Any]

    # Parsing metadata
    parse_warnings: list[str]

    def snapshot_hash(self) -> str:
        """Deterministic SHA-256 of normalized snapshot scalar fields."""
        payload = {
            "asin": self.asin,
            "product_type": self.product_type,
            "title": self.title,
            "brand": self.brand,
            "root_category": self.root_category,
            "parent_asin": self.parent_asin,
            "package_length_mm": self.package_length_mm,
            "package_width_mm": self.package_width_mm,
            "package_height_mm": self.package_height_mm,
            "package_weight_g": self.package_weight_g,
            "fba_pick_pack_fee_cents": self.fba_pick_pack_fee_cents,
            "referral_fee_percent": self.referral_fee_percent,
            "monthly_sold": self.monthly_sold,
            "return_rate_flag": self.return_rate_flag,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()


def _safe_int(raw: Any, default: Optional[int] = None) -> Optional[int]:
    if raw is None:
        return default
    try:
        return int(raw)
    except (ValueError, TypeError):
        return default


def _safe_str(raw: Any) -> Optional[str]:
    if raw is None:
        return None
    s = str(raw).strip()
    return s if s else None


def _keepa_ts(raw: Any) -> tuple[Optional[int], Optional[datetime]]:
    """Return (keepa_time, utc_datetime) or (None, None) if missing/invalid."""
    kt = _safe_int(raw)
    if kt is None or kt < 0:
        return None, None
    return kt, keepa_time_to_utc(kt)


def parse_product(raw: dict[str, Any]) -> ParsedProduct:
    """Parse a single Keepa product object into a ParsedProduct.

    Preserves missing data as None. Never converts missing to zero.
    Flags unexpected structures as parse_warnings.
    """
    warnings: list[str] = []
    asin = raw.get("asin", "")
    if not asin:
        warnings.append("asin is missing from product object")

    product_type = _safe_int(raw.get("productType"), 0) or 0

    # Basic scalars
    title = _safe_str(raw.get("title"))
    brand = _safe_str(raw.get("brand"))
    root_category = _safe_int(raw.get("rootCategory"))
    parent_asin = _safe_str(raw.get("parentAsin"))
    is_variation_parent = product_type == 5

    # Timestamps
    listing_kt, listing_utc = _keepa_ts(raw.get("listedSince"))
    tracking_kt, tracking_utc = _keepa_ts(raw.get("trackingSince"))
    last_update_kt, last_update_utc = _keepa_ts(raw.get("lastUpdate"))

    # Dimensions
    pkg = raw.get("packageDimension") or {}
    length_mm = _safe_int(pkg.get("length"))
    width_mm = _safe_int(pkg.get("width"))
    height_mm = _safe_int(pkg.get("height"))
    weight_g = _safe_int(raw.get("packageWeight"))

    # Fees
    fba_fees_obj = raw.get("fbaFees") or {}
    fba_pick_pack = _safe_int(fba_fees_obj.get("pickAndPackFee"))
    referral_pct = _safe_int(raw.get("referralFeePercentage"))

    # Monthly sold badge
    ms_raw = raw.get("monthlySold")
    if ms_raw is None:
        monthly_sold = None
        monthly_sold_is_missing = True
    else:
        monthly_sold = _safe_int(ms_raw)
        monthly_sold_is_missing = False

    # Return rate
    return_rate_raw = raw.get("returnRate")
    return_rate_flag = _safe_int(return_rate_raw)

    # Hazardous / battery
    hazmat = raw.get("hazardousMaterials")
    is_hazardous = bool(hazmat) if hazmat is not None else None
    battery_raw = raw.get("batteryType")
    has_battery = (battery_raw is not None and battery_raw != 0) if battery_raw is not None else None

    # History arrays (from csv field which Keepa uses)
    csv = raw.get("csv") or []

    def _hist(idx: int, name: str) -> list[HistoryPoint]:
        if idx < len(csv) and csv[idx] is not None:
            pts = parse_history_array(csv[idx])
            if not pts and csv[idx]:
                warnings.append(f"{name}: history array has odd length, skipped")
            return pts
        return []

    # Keepa csv indices (from documentation):
    # 0=AMAZON, 1=NEW, 2=USED, 3=SALES, 10=RATING, 11=COUNT_REVIEWS
    # 16=BUY_BOX_SHIPPING, 22=MONTHLY_SOLD
    price_amazon_history = _hist(0, "price_amazon")
    price_buybox_history = _hist(16, "price_buybox")
    sales_rank_history = _hist(3, "sales_rank")
    review_count_history = _hist(11, "review_count")
    rating_history = _hist(10, "rating")
    monthly_sold_hist_raw = raw.get("monthlySoldHistory") or []
    monthly_sold_history = parse_history_array(monthly_sold_hist_raw) if monthly_sold_hist_raw else []

    # Extras: collect fields not individually mapped
    known_keys = {
        "asin", "productType", "title", "brand", "rootCategory", "parentAsin",
        "listedSince", "trackingSince", "lastUpdate", "packageDimension",
        "packageWeight", "fbaFees", "referralFeePercentage", "monthlySold",
        "monthlySoldHistory", "returnRate", "hazardousMaterials", "batteryType", "csv",
    }
    extras = {k: v for k, v in raw.items() if k not in known_keys}

    marketplace = _safe_int(raw.get("domainId"), 1) or 1

    return ParsedProduct(
        asin=asin,
        marketplace=marketplace,
        product_type=product_type,
        title=title,
        brand=brand,
        root_category=root_category,
        parent_asin=parent_asin,
        is_variation_parent=is_variation_parent,
        listing_created_keepa=listing_kt,
        listing_created_utc=listing_utc,
        tracking_since_keepa=tracking_kt,
        tracking_since_utc=tracking_utc,
        last_update_keepa=last_update_kt,
        last_update_utc=last_update_utc,
        package_length_mm=length_mm,
        package_width_mm=width_mm,
        package_height_mm=height_mm,
        package_weight_g=weight_g,
        fba_pick_pack_fee_cents=fba_pick_pack,
        referral_fee_percent=referral_pct,
        monthly_sold=monthly_sold,
        monthly_sold_is_missing=monthly_sold_is_missing,
        return_rate_flag=return_rate_flag,
        is_hazardous=is_hazardous,
        has_battery=has_battery,
        price_amazon_history=price_amazon_history,
        price_buybox_history=price_buybox_history,
        sales_rank_history=sales_rank_history,
        review_count_history=review_count_history,
        rating_history=rating_history,
        monthly_sold_history=monthly_sold_history,
        extras=extras,
        parse_warnings=warnings,
    )
