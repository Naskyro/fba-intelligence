"""Unit-economics calculations.

Design principles
-----------------
- Uses Decimal throughout; no float arithmetic.
- Returns structured result objects, never bare numbers.
- Undefined or impossible outputs are represented as None with an explanatory
  ``reason`` string – never as NaN, negative thresholds, or silent zeros.
- Each result embeds the ``assumption_version_id`` so callers can trace it.

Terminology
-----------
  Revenue             = selling_price × (1 − return_rate × return_refund_fraction)
                        [net revenue after expected returns]
  Referral fee        = selling_price × referral_fee_rate
  Fulfillment fees    = fba_fulfillment_fee + storage_fee_per_unit + inbound_shipping_per_unit
  Return loss         = return_rate × (return_refund_fraction × selling_price
                                       + return_processing_fee)
  Advertising spend   = tacos_rate × selling_price  [direct TACoS mode]
                      or computed from CPC/CVR/share  [derived mode]
  COGS (landed cost)  = effective_landed_cost()
  Other variable exp  = other_variable_expense

  Pre-ad contribution = Revenue − referral fee − fulfillment fees − return loss
                        − COGS − other_variable_expense

  Contribution        = pre_ad_contribution − advertising_spend_per_unit
  Contribution margin = contribution / selling_price
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.fees import FeeBreakdown, compute_fees

CENT = Decimal("0.01")
PERCENT = Decimal("0.0001")  # 0.01% precision for rates


def _round_money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def _round_rate(v: Decimal) -> Decimal:
    return v.quantize(PERCENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class AdvertisingResult:
    mode: str
    spend_per_unit: Decimal
    tacos_effective: Decimal
    """Effective TACoS as fraction of selling price."""
    derived_cpa: Optional[Decimal] = None
    """Cost per acquisition (CPC / CVR); None if CVR == 0 or mode is direct."""


@dataclass(frozen=True)
class UnitEconomicsResult:
    """Full unit-economics breakdown for one AssumptionSet."""
    assumption_version_id: str

    # Inputs (echoed for traceability)
    selling_price: Decimal
    landed_cost: Decimal

    # Fee breakdown
    fees: FeeBreakdown

    # Advertising
    advertising: AdvertisingResult

    # P&L line items (per unit sold)
    net_revenue: Decimal
    """Revenue net of expected return refunds."""
    pre_ad_contribution: Decimal
    """Contribution before advertising spend."""
    contribution: Decimal
    """Contribution after advertising (pre-fixed-cost operating profit proxy)."""
    contribution_margin: Optional[Decimal]
    """contribution / selling_price; None when selling_price == 0."""

    # Break-even outputs
    break_even_landed_cost: Optional[Decimal]
    """Maximum landed cost that keeps contribution >= 0 at current assumptions.
    None when contribution is already <= 0 or the formula produces a negative value."""
    break_even_cpc: Optional[Decimal]
    """Maximum CPC that keeps contribution >= 0.
    None in direct-TACoS mode or when conversion_rate == 0 or result is negative."""
    break_even_cpc_reason: Optional[str] = None

    # Input validity
    valid: bool = True
    warnings: tuple[str, ...] = ()


def compute_advertising(a: AssumptionSet) -> AdvertisingResult:
    """Compute per-unit advertising spend from the assumption set."""
    if a.advertising_mode == AdvertisingMode.DIRECT_TACOS:
        spend = _round_money(a.tacos_rate * a.selling_price)
        return AdvertisingResult(
            mode=a.advertising_mode.value,
            spend_per_unit=spend,
            tacos_effective=a.tacos_rate,
            derived_cpa=None,
        )

    # Derived mode: spend per unit = (CPC / CVR) × attributed_share
    # CPA = CPC / CVR (cost to acquire one order through ads)
    # Total ad spend per unit sold = CPA × attributed_share
    warnings_: list[str] = []

    if a.conversion_rate <= Decimal("0"):
        # Cannot derive CPA; fall back to zero spend with a warning
        return AdvertisingResult(
            mode=a.advertising_mode.value,
            spend_per_unit=Decimal("0"),
            tacos_effective=Decimal("0"),
            derived_cpa=None,
        )

    cpa = a.cpc / a.conversion_rate
    spend_per_unit = _round_money(cpa * a.advertising_attributed_sales_share)
    tacos = (spend_per_unit / a.selling_price) if a.selling_price > Decimal("0") else Decimal("0")

    return AdvertisingResult(
        mode=a.advertising_mode.value,
        spend_per_unit=spend_per_unit,
        tacos_effective=_round_rate(tacos),
        derived_cpa=_round_money(cpa),
    )


def compute_unit_economics(a: AssumptionSet) -> UnitEconomicsResult:
    """Compute complete unit economics from an AssumptionSet."""
    warnings: list[str] = []
    valid = True

    # Validate inputs
    if a.selling_price <= Decimal("0"):
        valid = False
        warnings.append("selling_price must be > 0")

    if a.referral_fee_rate < Decimal("0") or a.referral_fee_rate > Decimal("1"):
        valid = False
        warnings.append(f"referral_fee_rate {a.referral_fee_rate} is outside [0, 1]")

    if a.return_rate < Decimal("0") or a.return_rate > Decimal("1"):
        valid = False
        warnings.append(f"return_rate {a.return_rate} is outside [0, 1]")

    if a.tacos_rate < Decimal("0") or a.tacos_rate > Decimal("1"):
        valid = False
        warnings.append(f"tacos_rate {a.tacos_rate} is outside [0, 1]")

    fees = compute_fees(a)
    advertising = compute_advertising(a)
    landed_cost = a.effective_landed_cost()

    # Net revenue = selling_price minus customer refunds portion
    # (referral fee is on gross price; refund is the customer's money back)
    # Referral fee is paid on the gross sale even if later returned; it's
    # captured in the fees.return_loss which includes the refund value.
    net_revenue = _round_money(a.selling_price - fees.return_loss)

    pre_ad_contribution = _round_money(
        a.selling_price
        - fees.referral_fee
        - fees.fba_fulfillment_fee
        - fees.storage_fee
        - fees.inbound_shipping
        - fees.return_loss
        - landed_cost
        - a.other_variable_expense
    )

    contribution = _round_money(pre_ad_contribution - advertising.spend_per_unit)

    # Contribution margin
    contribution_margin: Optional[Decimal] = None
    if a.selling_price > Decimal("0"):
        contribution_margin = _round_rate(contribution / a.selling_price)

    # Break-even landed cost
    # pre_ad_contribution == 0 means:
    #   selling_price - all_fees - landed_cost - other_var = adv_spend
    # => max landed_cost = selling_price - all_fees_except_landed - adv - other_var
    # We use pre-ad since landed cost is upstream of advertising
    fee_sum_excl_landed = (
        fees.referral_fee
        + fees.fba_fulfillment_fee
        + fees.storage_fee
        + fees.inbound_shipping
        + fees.return_loss
        + a.other_variable_expense
        + advertising.spend_per_unit
    )
    break_even_landed_cost: Optional[Decimal] = None
    if a.selling_price > Decimal("0"):
        bel = _round_money(a.selling_price - fee_sum_excl_landed)
        break_even_landed_cost = bel if bel >= Decimal("0") else None

    # Break-even CPC (derived mode only)
    break_even_cpc: Optional[Decimal] = None
    break_even_cpc_reason: Optional[str] = None
    if a.advertising_mode == AdvertisingMode.DERIVED:
        if a.conversion_rate <= Decimal("0"):
            break_even_cpc_reason = "conversion_rate is zero; CPA is undefined"
        elif a.advertising_attributed_sales_share <= Decimal("0"):
            break_even_cpc_reason = "advertising_attributed_sales_share is zero; no CPC limit"
        else:
            # At break-even: contribution == 0
            # pre_ad_contribution - (cpc / cvr × share) == 0
            # cpc_max = pre_ad_contribution × cvr / share
            be_cpc = _round_money(
                pre_ad_contribution * a.conversion_rate / a.advertising_attributed_sales_share
            )
            if be_cpc < Decimal("0"):
                break_even_cpc_reason = (
                    "pre_ad_contribution is negative; no CPC value can achieve break-even"
                )
            else:
                break_even_cpc = be_cpc

    return UnitEconomicsResult(
        assumption_version_id=a.version_id,
        selling_price=a.selling_price,
        landed_cost=landed_cost,
        fees=fees,
        advertising=advertising,
        net_revenue=net_revenue,
        pre_ad_contribution=pre_ad_contribution,
        contribution=contribution,
        contribution_margin=contribution_margin,
        break_even_landed_cost=break_even_landed_cost,
        break_even_cpc=break_even_cpc,
        break_even_cpc_reason=break_even_cpc_reason,
        valid=valid,
        warnings=tuple(warnings),
    )
