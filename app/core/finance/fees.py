"""Amazon fee calculation helpers.

Fees are computed from AssumptionSet fields.  All values are Decimal.
Rounding convention: intermediate calculations stay full precision; only
final per-unit dollar outputs are rounded to 2 decimal places (cents).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.finance.assumptions import AssumptionSet

CENT = Decimal("0.01")


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class FeeBreakdown:
    """Per-unit fee components."""
    referral_fee: Decimal
    fba_fulfillment_fee: Decimal
    storage_fee: Decimal
    inbound_shipping: Decimal
    return_loss: Decimal
    """Expected per-unit revenue loss from returns.

    return_loss = return_rate × (refund_fraction × selling_price + return_processing_fee)
    """

    @property
    def total(self) -> Decimal:
        return (
            self.referral_fee
            + self.fba_fulfillment_fee
            + self.storage_fee
            + self.inbound_shipping
            + self.return_loss
        )


def compute_fees(a: AssumptionSet) -> FeeBreakdown:
    """Compute the per-unit fee breakdown from an AssumptionSet."""
    if a.selling_price <= Decimal("0"):
        return FeeBreakdown(
            referral_fee=Decimal("0"),
            fba_fulfillment_fee=Decimal("0"),
            storage_fee=Decimal("0"),
            inbound_shipping=Decimal("0"),
            return_loss=Decimal("0"),
        )

    referral_fee = _round_money(a.selling_price * a.referral_fee_rate)
    fba_fee = _round_money(a.fba_fulfillment_fee)
    storage = _round_money(a.storage_fee_per_unit)
    inbound = _round_money(a.inbound_shipping_per_unit)

    # Return loss per unit sold:
    #   rate × (refund_to_customer + return_processing_fee)
    return_refund = a.return_rate * (a.return_refund_fraction * a.selling_price + a.return_processing_fee)
    return_loss = _round_money(return_refund)

    return FeeBreakdown(
        referral_fee=referral_fee,
        fba_fulfillment_fee=fba_fee,
        storage_fee=storage,
        inbound_shipping=inbound,
        return_loss=return_loss,
    )
