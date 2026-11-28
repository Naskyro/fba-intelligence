"""Retail / Online Arbitrage deal model and ROI calculations.

A deal is one ASIN at a specific source price.  The tool calculates whether
it's worth buying, at what quantity, and at what selling price.

ROI definition (RA standard):
    ROI = contribution / source_cost × 100
    Target minimum: 30%  (configurable via settings)

Contribution = net_revenue − referral_fee − fba_fee − inbound_shipping
             − storage_allocation − return_loss − source_cost

Source cost = what you pay at Walmart / Target / etc. (landed at Amazon FC,
              so include prep and inbound if applicable).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Optional


CENT = Decimal("0.01")


class DealGate(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    REJECT = "REJECT"
    GATED = "GATED"                 # SP-API says you cannot list this
    AMAZON_ON_LISTING = "AMAZON_ON_LISTING"  # Amazon itself is a seller — avoid
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True)
class RaDeal:
    """Single retail-arbitrage deal evaluation."""
    asin: str
    marketplace: str
    source: str                     # e.g. "walmart.com", "target.com", "in-store"

    # Prices (all USD, Decimal)
    source_cost: Decimal            # what you pay at the retailer
    recommended_sell_price: Decimal # tool recommendation (see pricing.py)
    current_buybox_price: Optional[Decimal]
    avg_90d_buybox_price: Optional[Decimal]

    # Fees
    referral_fee: Decimal
    fba_fee: Decimal
    inbound_per_unit: Decimal
    storage_per_unit: Decimal
    return_loss: Decimal

    # Outputs
    contribution: Decimal
    roi_pct: Decimal                # contribution / source_cost × 100
    break_even_source_cost: Decimal # max you can pay and still hit min ROI

    # Flags
    gate: DealGate
    gate_reasons: list[str]
    amazon_is_seller: bool
    seller_count_fba: Optional[int]
    monthly_sold_estimate: Optional[int]
    monthly_sold_is_missing: bool

    # Keepa data age
    buybox_data_age_days: Optional[int]

    # Seller Amp deep link (populated by seller_amp.links)
    seller_amp_url: str = ""

    def is_viable(self) -> bool:
        return self.gate in (DealGate.PASS, DealGate.WARN)

    def net_revenue(self) -> Decimal:
        """Revenue after expected return refunds."""
        return self.recommended_sell_price * Decimal("0.97")  # ~3% return at full refund


@dataclass
class DealGateResult:
    gate: DealGate
    reasons: list[str] = field(default_factory=list)


def compute_deal(
    asin: str,
    source_cost: Decimal,
    sell_price: Decimal,
    referral_fee_rate: Decimal,     # e.g. Decimal("0.15")
    fba_fee: Decimal,
    inbound_per_unit: Decimal = Decimal("0.25"),
    storage_per_unit: Decimal = Decimal("0.25"),
    return_rate: Decimal = Decimal("0.05"),
    return_refund_fraction: Decimal = Decimal("1.0"),
    return_processing_fee: Decimal = Decimal("1.00"),
    current_buybox: Optional[Decimal] = None,
    avg_90d_buybox: Optional[Decimal] = None,
    amazon_is_seller: bool = False,
    seller_count_fba: Optional[int] = None,
    monthly_sold: Optional[int] = None,
    monthly_sold_is_missing: bool = True,
    buybox_data_age_days: Optional[int] = None,
    is_gated: bool = False,
    marketplace: str = "amazon.com",
    source: str = "",
    min_roi_pct: Decimal = Decimal("30"),
    recommended_sell_price: Optional[Decimal] = None,
) -> RaDeal:
    """Compute a full RA deal evaluation.

    Parameters
    ----------
    sell_price : Decimal
        The price you plan to sell at (usually = recommended_sell_price from pricing.py).
    min_roi_pct : Decimal
        Minimum acceptable ROI % (default 30).
    """
    rsp = recommended_sell_price if recommended_sell_price is not None else sell_price

    referral = (rsp * referral_fee_rate).quantize(CENT, ROUND_HALF_UP)
    return_loss = (return_rate * (return_refund_fraction * rsp + return_processing_fee)
                   ).quantize(CENT, ROUND_HALF_UP)
    contribution = (rsp - referral - fba_fee - inbound_per_unit
                    - storage_per_unit - return_loss - source_cost).quantize(CENT, ROUND_HALF_UP)

    roi_pct = Decimal("0")
    if source_cost > 0:
        roi_pct = (contribution / source_cost * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)

    # Break-even source cost at min_roi_pct
    # contribution = rsp - referral - fba_fee - inbound - storage - return_loss - source_cost
    # min_contribution = source_cost × (min_roi_pct/100)
    # source_cost × (1 + min_roi_pct/100) = rsp - referral - fba - inbound - storage - return_loss
    gross_after_fees = rsp - referral - fba_fee - inbound_per_unit - storage_per_unit - return_loss
    divisor = Decimal("1") + min_roi_pct / Decimal("100")
    break_even_source = (gross_after_fees / divisor).quantize(CENT, ROUND_HALF_UP)

    # Gate evaluation
    gate_result = _evaluate_gate(
        contribution=contribution,
        roi_pct=roi_pct,
        min_roi_pct=min_roi_pct,
        is_gated=is_gated,
        amazon_is_seller=amazon_is_seller,
        seller_count_fba=seller_count_fba,
        buybox_data_age_days=buybox_data_age_days,
        monthly_sold_is_missing=monthly_sold_is_missing,
        monthly_sold=monthly_sold,
    )

    return RaDeal(
        asin=asin,
        marketplace=marketplace,
        source=source,
        source_cost=source_cost,
        recommended_sell_price=rsp,
        current_buybox_price=current_buybox,
        avg_90d_buybox_price=avg_90d_buybox,
        referral_fee=referral,
        fba_fee=fba_fee,
        inbound_per_unit=inbound_per_unit,
        storage_per_unit=storage_per_unit,
        return_loss=return_loss,
        contribution=contribution,
        roi_pct=roi_pct,
        break_even_source_cost=break_even_source,
        gate=gate_result.gate,
        gate_reasons=gate_result.reasons,
        amazon_is_seller=amazon_is_seller,
        seller_count_fba=seller_count_fba,
        monthly_sold_estimate=monthly_sold,
        monthly_sold_is_missing=monthly_sold_is_missing,
        buybox_data_age_days=buybox_data_age_days,
    )


def _evaluate_gate(
    contribution: Decimal,
    roi_pct: Decimal,
    min_roi_pct: Decimal,
    is_gated: bool,
    amazon_is_seller: bool,
    seller_count_fba: Optional[int],
    buybox_data_age_days: Optional[int],
    monthly_sold_is_missing: bool,
    monthly_sold: Optional[int],
) -> DealGateResult:
    reasons = []

    if is_gated:
        return DealGateResult(DealGate.GATED, ["You are not eligible to list this ASIN"])

    if amazon_is_seller:
        return DealGateResult(DealGate.AMAZON_ON_LISTING,
                              ["Amazon is a seller on this listing — buy box competition is not viable"])

    if contribution < 0:
        reasons.append(f"Negative contribution (${contribution:.2f})")
        return DealGateResult(DealGate.REJECT, reasons)

    if roi_pct < min_roi_pct:
        reasons.append(f"ROI {roi_pct:.1f}% < minimum {min_roi_pct:.0f}%")
        return DealGateResult(DealGate.REJECT, reasons)

    # Warnings (viable but flagged)
    warns = []
    if buybox_data_age_days is not None and buybox_data_age_days > 7:
        warns.append(f"Buy box data is {buybox_data_age_days} days old — verify current price")
    if seller_count_fba is not None and seller_count_fba > 15:
        warns.append(f"{seller_count_fba} FBA sellers — high competition, buy box rotation likely")
    if monthly_sold_is_missing:
        warns.append("Monthly sold badge not available — demand is unconfirmed")
    elif monthly_sold is not None and monthly_sold < 10:
        warns.append(f"Low monthly sold ({monthly_sold}) — verify there is sufficient demand")
    if roi_pct < min_roi_pct + Decimal("5"):
        warns.append(f"ROI {roi_pct:.1f}% is close to the {min_roi_pct:.0f}% minimum — thin margin for error")

    if warns:
        return DealGateResult(DealGate.WARN, warns)

    return DealGateResult(DealGate.PASS, [])
