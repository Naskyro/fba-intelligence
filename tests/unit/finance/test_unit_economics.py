"""Golden and property-based tests for unit economics."""
from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.unit_economics import compute_unit_economics
from tests.fixtures.finance.golden_examples import (
    GOLDEN_1_ASSUMPTIONS,
    GOLDEN_1_EXPECTED,
    GOLDEN_2_ASSUMPTIONS,
    GOLDEN_2_EXPECTED,
    GOLDEN_3_ASSUMPTIONS,
    GOLDEN_3_EXPECTED,
    GOLDEN_4_ASSUMPTIONS,
    GOLDEN_4_EXPECTED,
    GOLDEN_5_ASSUMPTIONS,
)


# ── Golden tests ──────────────────────────────────────────────────────────────

class TestGolden1DirectTacos:
    def test_pre_ad_contribution(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.pre_ad_contribution == GOLDEN_1_EXPECTED["pre_ad_contribution"]

    def test_advertising_spend(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.advertising.spend_per_unit == GOLDEN_1_EXPECTED["advertising_spend_per_unit"]

    def test_contribution(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.contribution == GOLDEN_1_EXPECTED["contribution"]

    def test_contribution_margin(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.contribution_margin == GOLDEN_1_EXPECTED["contribution_margin"]

    def test_valid(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.valid is True

    def test_no_warnings(self):
        result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
        assert result.warnings == ()


class TestGolden2DerivedAdvertising:
    def test_pre_ad_contribution(self):
        result = compute_unit_economics(GOLDEN_2_ASSUMPTIONS)
        assert result.pre_ad_contribution == GOLDEN_2_EXPECTED["pre_ad_contribution"]

    def test_advertising_spend(self):
        result = compute_unit_economics(GOLDEN_2_ASSUMPTIONS)
        assert result.advertising.spend_per_unit == GOLDEN_2_EXPECTED["advertising_spend_per_unit"]

    def test_contribution(self):
        result = compute_unit_economics(GOLDEN_2_ASSUMPTIONS)
        assert result.contribution == GOLDEN_2_EXPECTED["contribution"]

    def test_contribution_margin(self):
        result = compute_unit_economics(GOLDEN_2_ASSUMPTIONS)
        assert result.contribution_margin == GOLDEN_2_EXPECTED["contribution_margin"]

    def test_break_even_cpc(self):
        result = compute_unit_economics(GOLDEN_2_ASSUMPTIONS)
        assert result.break_even_cpc == GOLDEN_2_EXPECTED["break_even_cpc"]


class TestGolden3ItemizedLandedCost:
    def test_landed_cost_total(self):
        a = GOLDEN_3_ASSUMPTIONS
        assert a.effective_landed_cost() == GOLDEN_3_EXPECTED["landed_cost_total"]

    def test_contribution_matches_flat(self):
        result = compute_unit_economics(GOLDEN_3_ASSUMPTIONS)
        assert result.contribution == GOLDEN_3_EXPECTED["contribution"]


class TestGolden4NegativeContribution:
    def test_contribution_is_negative(self):
        result = compute_unit_economics(GOLDEN_4_ASSUMPTIONS)
        assert result.contribution < Decimal("0")

    def test_valid_input(self):
        result = compute_unit_economics(GOLDEN_4_ASSUMPTIONS)
        assert result.valid is True  # input is valid; output is just negative


class TestGolden5MatureProduct:
    def test_meets_target_margin(self):
        result = compute_unit_economics(GOLDEN_5_ASSUMPTIONS)
        assert result.contribution_margin is not None
        assert result.contribution_margin >= GOLDEN_5_ASSUMPTIONS.target_contribution_margin


# ── Edge cases ────────────────────────────────────────────────────────────────

def test_zero_selling_price_invalid():
    a = AssumptionSet(selling_price=Decimal("0"))
    result = compute_unit_economics(a)
    assert result.valid is False
    assert result.contribution_margin is None


def test_zero_conversion_rate_derived_mode():
    a = AssumptionSet(
        selling_price=Decimal("29.99"),
        advertising_mode=AdvertisingMode.DERIVED,
        cpc=Decimal("0.80"),
        conversion_rate=Decimal("0"),
        advertising_attributed_sales_share=Decimal("0.80"),
    )
    result = compute_unit_economics(a)
    # Should not raise; spend defaults to 0 when CVR is 0
    assert result.advertising.spend_per_unit == Decimal("0")


def test_break_even_cpc_none_when_pre_ad_negative():
    """When pre-ad contribution is negative, break-even CPC should be None."""
    a = AssumptionSet(
        selling_price=Decimal("10.00"),
        referral_fee_rate=Decimal("0.15"),
        fba_fulfillment_fee=Decimal("6.00"),
        landed_cost=Decimal("5.00"),
        advertising_mode=AdvertisingMode.DERIVED,
        cpc=Decimal("0.50"),
        conversion_rate=Decimal("0.10"),
        advertising_attributed_sales_share=Decimal("0.80"),
    )
    result = compute_unit_economics(a)
    assert result.pre_ad_contribution < Decimal("0")
    assert result.break_even_cpc is None
    assert result.break_even_cpc_reason is not None


def test_break_even_cpc_none_in_direct_tacos_mode():
    result = compute_unit_economics(GOLDEN_1_ASSUMPTIONS)
    assert result.break_even_cpc is None


# ── Property-based tests ──────────────────────────────────────────────────────

_decimal_price = st.decimals(min_value="5.00", max_value="500.00", places=2, allow_nan=False, allow_infinity=False)
_decimal_rate = st.decimals(min_value="0.00", max_value="0.50", places=4, allow_nan=False, allow_infinity=False)
_decimal_cost = st.decimals(min_value="0.00", max_value="100.00", places=2, allow_nan=False, allow_infinity=False)


@given(
    price=_decimal_price,
    landed_cost=_decimal_cost,
    tacos=_decimal_rate,
)
@settings(max_examples=200)
def test_monotone_higher_landed_cost_does_not_increase_contribution(
    price: Decimal,
    landed_cost: Decimal,
    tacos: Decimal,
):
    """Higher landed cost cannot increase contribution (all else equal)."""
    base = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=tacos,
    )
    higher = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost + Decimal("1.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=tacos,
    )
    r_base = compute_unit_economics(base)
    r_higher = compute_unit_economics(higher)
    assert r_higher.contribution <= r_base.contribution


@given(
    price=_decimal_price,
    landed_cost=_decimal_cost,
    tacos=_decimal_rate,
)
@settings(max_examples=200)
def test_monotone_higher_tacos_does_not_increase_contribution(
    price: Decimal,
    landed_cost: Decimal,
    tacos: Decimal,
):
    """Higher TACoS cannot increase contribution (all else equal)."""
    assume(tacos <= Decimal("0.49"))
    base = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=tacos,
    )
    higher = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=tacos + Decimal("0.01"),
    )
    r_base = compute_unit_economics(base)
    r_higher = compute_unit_economics(higher)
    assert r_higher.contribution <= r_base.contribution


@given(
    price=_decimal_price,
    landed_cost=_decimal_cost,
    return_rate=st.decimals(min_value="0.00", max_value="0.49", places=4, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200)
def test_monotone_higher_return_rate_does_not_increase_contribution(
    price: Decimal,
    landed_cost: Decimal,
    return_rate: Decimal,
):
    """Higher return rate cannot increase contribution."""
    assume(return_rate <= Decimal("0.49"))
    base = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        return_rate=return_rate,
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.10"),
    )
    higher = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        return_rate=return_rate + Decimal("0.01"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.10"),
    )
    r_base = compute_unit_economics(base)
    r_higher = compute_unit_economics(higher)
    assert r_higher.contribution <= r_base.contribution


@given(
    price=_decimal_price,
    landed_cost=_decimal_cost,
    cpc=st.decimals(min_value="0.01", max_value="5.00", places=2, allow_nan=False, allow_infinity=False),
    cvr=st.decimals(min_value="0.01", max_value="0.50", places=4, allow_nan=False, allow_infinity=False),
    share=st.decimals(min_value="0.01", max_value="1.00", places=4, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200)
def test_monotone_higher_cpc_does_not_increase_contribution_derived_mode(
    price: Decimal,
    landed_cost: Decimal,
    cpc: Decimal,
    cvr: Decimal,
    share: Decimal,
):
    """Higher CPC cannot increase contribution in derived mode."""
    base = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DERIVED,
        cpc=cpc,
        conversion_rate=cvr,
        advertising_attributed_sales_share=share,
    )
    higher = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DERIVED,
        cpc=cpc + Decimal("0.10"),
        conversion_rate=cvr,
        advertising_attributed_sales_share=share,
    )
    r_base = compute_unit_economics(base)
    r_higher = compute_unit_economics(higher)
    assert r_higher.contribution <= r_base.contribution


@given(
    price=_decimal_price,
    landed_cost=_decimal_cost,
    tacos=_decimal_rate,
)
@settings(max_examples=200)
def test_contribution_margin_bounded(price: Decimal, landed_cost: Decimal, tacos: Decimal):
    """Contribution margin is always <= 1 when inputs are valid.
    It has no lower bound: when landed_cost >> selling_price the margin can exceed -1.
    """
    a = AssumptionSet(
        selling_price=price,
        landed_cost=landed_cost,
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=tacos,
    )
    r = compute_unit_economics(a)
    if r.valid and r.contribution_margin is not None:
        assert r.contribution_margin <= Decimal("1")
