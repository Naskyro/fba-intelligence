"""Amazon FBA fee rate cards — 2026 and 2027 schedules.

Rates are hand-entered versioned config, as specified in the paper trading spec.
Source: Amazon US FBA fulfillment fee changes page, effective 2026-01-15.

Usage:
    card = get_fee_card("2026")
    fba_fee = card.fba_fee("large_standard", weight_oz=12, price=Decimal("24.99"))
    referral = card.referral_fee("home_kitchen", price=Decimal("24.99"))

All fees are returned as Decimal.  The 3.5% fuel/logistics surcharge is applied
inside fba_fee() per the spec formula: fba(x) = rate_card(...) * 1.035
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional


CENT = Decimal("0.01")
SURCHARGE = Decimal("1.035")
OVERSIZE_PRICE_ADJ = Decimal("0.26")  # added when price > $50 for standard


# ---------------------------------------------------------------------------
# Size tiers
# ---------------------------------------------------------------------------
SMALL_STANDARD = "small_standard"
LARGE_STANDARD = "large_standard"
SMALL_BULKY = "small_bulky"
LARGE_BULKY = "large_bulky"
EXTRA_LARGE = "extra_large"


def classify_size_tier(
    weight_oz: float,
    longest_side_in: float,
    median_side_in: float,
    shortest_side_in: float,
) -> str:
    """Classify an item into an Amazon size tier."""
    weight_lb = weight_oz / 16

    if (longest_side_in <= 15 and median_side_in <= 12 and shortest_side_in <= 0.75
            and weight_lb <= 1):
        return SMALL_STANDARD

    if (longest_side_in <= 18 and median_side_in <= 14 and shortest_side_in <= 8
            and weight_lb <= 20):
        return LARGE_STANDARD

    if (longest_side_in <= 22 and median_side_in <= 18 and shortest_side_in <= 14
            and weight_lb <= 50):
        return SMALL_BULKY

    if (longest_side_in <= 59 and median_side_in <= 33 and weight_lb <= 50):
        return LARGE_BULKY

    return EXTRA_LARGE


# ---------------------------------------------------------------------------
# FBA fulfillment fee tables
# ---------------------------------------------------------------------------

# Each row: (max_weight_oz, base_fee_dollars)
# Source: Amazon 2026 US FBA fee page, non-apparel, $10-$50 price band
# Effective 2026-01-15; before 3.5% surcharge

_2026_SMALL_STANDARD = [
    (4,   Decimal("3.06")),
    (8,   Decimal("3.15")),
    (12,  Decimal("3.24")),
    (16,  Decimal("3.33")),
]

_2026_LARGE_STANDARD = [
    (4,   Decimal("3.73")),
    (8,   Decimal("3.95")),
    (12,  Decimal("4.20")),
    (16,  Decimal("4.60")),
    (20,  Decimal("5.04")),   # 1-1.25 lb
    (24,  Decimal("5.42")),   # 1.25-1.5 lb
    (28,  Decimal("5.69")),   # 1.5-1.75 lb
    (32,  Decimal("6.10")),   # 1.75-2 lb
    (48,  Decimal("6.39")),   # 2-3 lb (midpoint; per-oz incremental applies above 3lb)
    (192, None),               # > 3 lb: base + incremental (see _large_standard_over_3lb)
]

_LARGE_STANDARD_OVER_3LB_BASE = Decimal("6.67")
_LARGE_STANDARD_OVER_3LB_INCR = Decimal("0.08")  # per 4 oz above 3 lb = $0.02/oz

# Small bulky (formerly "small oversize")
_2026_SMALL_BULKY = [
    (192, Decimal("9.61")),   # up to 12 lb
    (480, Decimal("11.44")),  # 12-30 lb (approx)
    (800, Decimal("14.65")),  # up to 50 lb
]
_SMALL_BULKY_INCR_BASE = Decimal("9.61")

# 2027 rates (effective 2027-01-15) — conservative +3% assumption pending official release
def _inflate(table: list, factor: Decimal = Decimal("1.03")) -> list:
    return [(w, (f * factor).quantize(CENT, ROUND_HALF_UP)) for w, f in table if f is not None]


_2027_SMALL_STANDARD = _inflate(_2026_SMALL_STANDARD)
_2027_LARGE_STANDARD = _inflate(_2026_LARGE_STANDARD)


# ---------------------------------------------------------------------------
# Referral fee rates (percentage of sale price, floor $0.30)
# ---------------------------------------------------------------------------

REFERRAL_RATES: dict[str, Decimal] = {
    # Category slug → rate
    "home_kitchen":         Decimal("0.15"),
    "tools_home_improvement": Decimal("0.15"),
    "sports_outdoors":      Decimal("0.15"),
    "garden_outdoor":       Decimal("0.15"),
    "pet_supplies":         Decimal("0.15"),
    "office_products":      Decimal("0.15"),
    "toys_games":           Decimal("0.15"),
    "beauty":               Decimal("0.08"),   # low-price beauty tier (varies)
    "health_household":     Decimal("0.08"),
    "grocery":              Decimal("0.08"),
    "electronics":          Decimal("0.08"),
    "clothing_shoes":       Decimal("0.17"),
    "books":                Decimal("0.15"),
    "default":              Decimal("0.15"),
}

REFERRAL_FLOOR = Decimal("0.30")


# ---------------------------------------------------------------------------
# Storage rates ($/cubic foot/month, non-peak = Jan-Sep, peak = Oct-Dec)
# ---------------------------------------------------------------------------

_2026_STORAGE = {
    "standard_non_peak":  Decimal("0.78"),
    "standard_peak":      Decimal("2.40"),
    "oversize_non_peak":  Decimal("0.56"),
    "oversize_peak":      Decimal("1.40"),
}


# ---------------------------------------------------------------------------
# FeeCard class
# ---------------------------------------------------------------------------

@dataclass
class FeeCard:
    version: str                        # e.g. "2026"
    effective_from: date
    effective_to: Optional[date]
    _small_std_table: list = field(default_factory=list)
    _large_std_table: list = field(default_factory=list)
    _storage: dict = field(default_factory=dict)

    def fba_fee(
        self,
        size_tier: str,
        weight_oz: float,
        price: Decimal,
        is_apparel: bool = False,
    ) -> Decimal:
        """Return FBA fulfillment fee including 3.5% surcharge.

        price_band: items priced > $50 add $0.26 surcharge on top of base fee.
        """
        base = self._lookup_base_fee(size_tier, weight_oz)
        if price > Decimal("50.00"):
            base = base + OVERSIZE_PRICE_ADJ
        fee = (base * SURCHARGE).quantize(CENT, ROUND_HALF_UP)
        return fee

    def referral_fee(self, category: str, price: Decimal) -> Decimal:
        """Return referral fee — max(rate × price, $0.30)."""
        rate = REFERRAL_RATES.get(category, REFERRAL_RATES["default"])
        return max(rate * price, REFERRAL_FLOOR).quantize(CENT, ROUND_HALF_UP)

    def storage_fee(
        self,
        cubic_feet: float,
        days: int,
        size_tier: str,
        month: int = 6,     # 1=Jan..12=Dec; non-peak default
    ) -> Decimal:
        """Return storage cost for `days` days."""
        is_peak = month in (10, 11, 12)
        is_oversize = size_tier not in (SMALL_STANDARD, LARGE_STANDARD)
        if is_oversize:
            rate = self._storage["oversize_peak"] if is_peak else self._storage["oversize_non_peak"]
        else:
            rate = self._storage["standard_peak"] if is_peak else self._storage["standard_non_peak"]
        months = Decimal(str(days)) / Decimal("30")
        return (Decimal(str(cubic_feet)) * rate * months).quantize(CENT, ROUND_HALF_UP)

    def _lookup_base_fee(self, size_tier: str, weight_oz: float) -> Decimal:
        if size_tier == SMALL_STANDARD:
            table = self._small_std_table
        elif size_tier == LARGE_STANDARD:
            table = self._large_std_table
        else:
            # Simple placeholder for bulky/oversize — refine when needed
            return Decimal("9.61")

        for max_oz, fee in table:
            if fee is None:
                # large standard over 3lb (48oz): base + incremental per 4oz above 48oz
                oz_above = max(0, weight_oz - 48)
                increments = int(oz_above / 4) + (1 if oz_above % 4 else 0)
                return _LARGE_STANDARD_OVER_3LB_BASE + (Decimal(str(increments)) * _LARGE_STANDARD_OVER_3LB_INCR)
            if weight_oz <= max_oz:
                return fee

        raise ValueError(f"Cannot determine FBA fee for size_tier={size_tier}, weight_oz={weight_oz}")


# ---------------------------------------------------------------------------
# Public accessors
# ---------------------------------------------------------------------------

_CARDS: dict[str, FeeCard] = {
    "2026": FeeCard(
        version="2026",
        effective_from=date(2026, 1, 15),
        effective_to=date(2027, 1, 14),
        _small_std_table=_2026_SMALL_STANDARD,
        _large_std_table=_2026_LARGE_STANDARD,
        _storage=_2026_STORAGE,
    ),
    "2027": FeeCard(
        version="2027",
        effective_from=date(2027, 1, 15),
        effective_to=None,
        _small_std_table=_2027_SMALL_STANDARD,
        _large_std_table=_2027_LARGE_STANDARD,
        _storage=_2026_STORAGE,   # update when official 2027 rates released
    ),
}


def get_fee_card(version: str) -> FeeCard:
    """Return a fee card by version string ('2026' or '2027')."""
    if version not in _CARDS:
        raise ValueError(f"Unknown fee card version: {version}. Available: {list(_CARDS)}")
    return _CARDS[version]


def get_fee_card_for_date(as_of: date) -> FeeCard:
    """Return the fee card in effect on the given date."""
    for card in sorted(_CARDS.values(), key=lambda c: c.effective_from, reverse=True):
        if as_of >= card.effective_from:
            return card
    return _CARDS["2026"]
