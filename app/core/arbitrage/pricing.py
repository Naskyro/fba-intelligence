"""Pricing recommendations for retail arbitrage.

Given Keepa buy-box history for an ASIN, recommends a selling price that:
  1. Is competitive enough to win the buy box
  2. Maintains your minimum ROI at your source cost
  3. Avoids pricing into a price-war

Logic
-----
1. Take the last N days of buy-box price history from Keepa (default 90).
2. Filter out OOS sentinel (-1) periods.
3. Compute: current price, 30-day median, 90-day median, floor (5th percentile).
4. Recommend = min(current, 90d_median) - $0.01 (just below the market).
5. If that price produces ROI < minimum, raise recommended to break-even price.
6. If break-even is ABOVE the current buy box, the deal is not viable at this source cost.

Price stability flag:
  cv = std_dev / mean of 90-day prices
  cv > 0.15 → "volatile" → warn (prices may crash)
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

CENT = Decimal("0.01")


@dataclass(frozen=True)
class PriceAnalysis:
    """Results of buy-box price analysis from Keepa history."""
    asin: str

    # Computed from history
    current_buybox_cents: Optional[int]     # most recent non-OOS point
    median_30d_cents: Optional[int]
    median_90d_cents: Optional[int]
    floor_90d_cents: Optional[int]          # 5th percentile
    data_points_90d: int
    is_price_volatile: bool                 # cv > 0.15
    cv_90d: Optional[float]                 # coefficient of variation

    # Recommendation
    recommended_price: Optional[Decimal]    # None if data insufficient
    recommended_price_rationale: str

    # Data quality
    data_age_days: Optional[int]            # days since last buybox update
    has_sufficient_history: bool            # >= 10 non-OOS points in 90 days


def analyze_buybox_history(
    asin: str,
    buybox_history: list,               # list[HistoryPoint] from parser
    min_roi_pct: Decimal = Decimal("30"),
    source_cost: Optional[Decimal] = None,
    referral_fee_rate: Decimal = Decimal("0.15"),
    fba_fee: Decimal = Decimal("4.00"),
    inbound_per_unit: Decimal = Decimal("0.25"),
    storage_per_unit: Decimal = Decimal("0.25"),
    return_loss: Decimal = Decimal("0.90"),
    days_window: int = 90,
    reference_time_utc=None,            # datetime; defaults to most recent point
) -> PriceAnalysis:
    """Analyse buy-box price history and produce a pricing recommendation.

    Parameters
    ----------
    buybox_history : list[HistoryPoint]
        From parse_product().price_buybox_history (cents, sentinel -1 = OOS).
    source_cost : Decimal, optional
        Your cost at the retailer.  If supplied, the recommendation is adjusted
        to ensure minimum ROI.
    """
    from datetime import datetime, timezone, timedelta

    if not buybox_history:
        return PriceAnalysis(
            asin=asin,
            current_buybox_cents=None,
            median_30d_cents=None,
            median_90d_cents=None,
            floor_90d_cents=None,
            data_points_90d=0,
            is_price_volatile=False,
            cv_90d=None,
            recommended_price=None,
            recommended_price_rationale="No buy-box history available",
            data_age_days=None,
            has_sufficient_history=False,
        )

    now = reference_time_utc or datetime.now(timezone.utc)
    cutoff_90 = now - timedelta(days=days_window)
    cutoff_30 = now - timedelta(days=30)

    # Filter out OOS sentinels
    present = [p for p in buybox_history if not p.is_missing and p.value is not None]
    if not present:
        return PriceAnalysis(
            asin=asin,
            current_buybox_cents=None,
            median_30d_cents=None,
            median_90d_cents=None,
            floor_90d_cents=None,
            data_points_90d=0,
            is_price_volatile=False,
            cv_90d=None,
            recommended_price=None,
            recommended_price_rationale="All buy-box data points are OOS (sentinel -1)",
            data_age_days=None,
            has_sufficient_history=False,
        )

    # Most recent point
    most_recent = max(present, key=lambda p: p.event_utc)
    current_cents = most_recent.value
    age_days = (now - most_recent.event_utc).days

    # Window buckets
    pts_90d = [p.value for p in present if p.event_utc >= cutoff_90]
    pts_30d = [p.value for p in present if p.event_utc >= cutoff_30]

    # Fallback: use all history if window has no points
    if not pts_90d:
        pts_90d = [p.value for p in present]

    median_90 = int(statistics.median(pts_90d)) if pts_90d else None
    median_30 = int(statistics.median(pts_30d)) if pts_30d else None
    floor_90 = int(sorted(pts_90d)[max(0, int(len(pts_90d) * 0.05))]) if pts_90d else None

    # Volatility: coefficient of variation
    cv = None
    is_volatile = False
    if len(pts_90d) >= 3:
        mean_p = statistics.mean(pts_90d)
        stdev_p = statistics.stdev(pts_90d)
        cv = stdev_p / mean_p if mean_p > 0 else 0.0
        is_volatile = cv > 0.15

    has_sufficient = len(pts_90d) >= 10

    # Recommended price: min(current, median_90d) - $0.01
    base_cents = min(c for c in [current_cents, median_90] if c is not None)
    rec_cents = base_cents - 1  # -$0.01 in cents
    rationale_parts = [
        f"min(current ${current_cents/100:.2f}, 90d-median ${(median_90 or 0)/100:.2f}) - $0.01"
    ]

    # Adjust upward if source_cost given and min ROI not met
    rec_price = Decimal(str(rec_cents)) / Decimal("100")
    if source_cost is not None and source_cost > 0:
        # Minimum viable price to achieve min_roi_pct
        # sell_price × (1 - referral) - fba - inbound - storage - return_loss - source_cost
        #   >= source_cost × min_roi_pct / 100
        # sell_price × (1 - referral) >= source_cost × (1 + min_roi/100) + fba + inbound + storage + return_loss
        min_gross = (source_cost * (Decimal("1") + min_roi_pct / Decimal("100"))
                     + fba_fee + inbound_per_unit + storage_per_unit + return_loss)
        min_price = (min_gross / (Decimal("1") - referral_fee_rate)).quantize(CENT, ROUND_HALF_UP)
        if rec_price < min_price:
            rec_price = min_price
            rationale_parts.append(
                f"raised to ${min_price:.2f} to achieve {min_roi_pct:.0f}% ROI at "
                f"source cost ${source_cost:.2f}"
            )

    if is_volatile:
        rationale_parts.append("WARNING: price is volatile (CV > 15%) — verify before sourcing")

    return PriceAnalysis(
        asin=asin,
        current_buybox_cents=current_cents,
        median_30d_cents=median_30,
        median_90d_cents=median_90,
        floor_90d_cents=floor_90,
        data_points_90d=len(pts_90d),
        is_price_volatile=is_volatile,
        cv_90d=round(cv, 4) if cv is not None else None,
        recommended_price=rec_price.quantize(CENT, ROUND_HALF_UP),
        recommended_price_rationale=" | ".join(rationale_parts),
        data_age_days=age_days,
        has_sufficient_history=has_sufficient,
    )
