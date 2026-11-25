"""Golden tests for fee calculations."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.finance.fees import compute_fees
from tests.fixtures.finance.golden_examples import GOLDEN_1_ASSUMPTIONS, GOLDEN_1_EXPECTED


def test_referral_fee_golden_1():
    fees = compute_fees(GOLDEN_1_ASSUMPTIONS)
    assert fees.referral_fee == GOLDEN_1_EXPECTED["referral_fee"]


def test_fba_fulfillment_fee_golden_1():
    fees = compute_fees(GOLDEN_1_ASSUMPTIONS)
    assert fees.fba_fulfillment_fee == GOLDEN_1_EXPECTED["fba_fulfillment_fee"]


def test_storage_fee_golden_1():
    fees = compute_fees(GOLDEN_1_ASSUMPTIONS)
    assert fees.storage_fee == GOLDEN_1_EXPECTED["storage_fee"]


def test_inbound_shipping_golden_1():
    fees = compute_fees(GOLDEN_1_ASSUMPTIONS)
    assert fees.inbound_shipping == GOLDEN_1_EXPECTED["inbound_shipping"]


def test_return_loss_golden_1():
    fees = compute_fees(GOLDEN_1_ASSUMPTIONS)
    assert fees.return_loss == GOLDEN_1_EXPECTED["return_loss"]


def test_zero_selling_price_produces_zero_fees():
    from app.core.finance.assumptions import AssumptionSet
    a = AssumptionSet(selling_price=Decimal("0"))
    fees = compute_fees(a)
    assert fees.total == Decimal("0")


def test_return_loss_zero_when_return_rate_zero():
    from app.core.finance.assumptions import AssumptionSet
    a = AssumptionSet(
        selling_price=Decimal("29.99"),
        return_rate=Decimal("0"),
        return_refund_fraction=Decimal("1"),
        return_processing_fee=Decimal("1.00"),
    )
    fees = compute_fees(a)
    assert fees.return_loss == Decimal("0.00")
