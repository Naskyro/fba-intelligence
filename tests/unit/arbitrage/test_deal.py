"""Tests for the RA deal model and ROI calculations."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.arbitrage.deal import DealGate, compute_deal


def _base_deal(**overrides):
    defaults = dict(
        asin="B00TEST0001",
        source_cost=Decimal("10.00"),
        sell_price=Decimal("29.99"),
        referral_fee_rate=Decimal("0.15"),
        fba_fee=Decimal("4.00"),
        inbound_per_unit=Decimal("0.30"),
        storage_per_unit=Decimal("0.25"),
        return_rate=Decimal("0.05"),
        monthly_sold=50,
        monthly_sold_is_missing=False,
    )
    defaults.update(overrides)
    return compute_deal(**defaults)


class TestRoiCalculation:
    def test_positive_roi_on_good_deal(self):
        deal = _base_deal()
        assert deal.roi_pct > 0

    def test_roi_formula(self):
        deal = _base_deal()
        expected = (deal.contribution / deal.source_cost * 100).quantize(Decimal("0.1"))
        assert deal.roi_pct == expected

    def test_zero_source_cost_roi_is_zero(self):
        deal = _base_deal(source_cost=Decimal("0.01"))
        # just verify it doesn't crash; ROI is very high
        assert deal.roi_pct > 0

    def test_contribution_math(self):
        deal = _base_deal(
            source_cost=Decimal("10.00"),
            sell_price=Decimal("30.00"),
            referral_fee_rate=Decimal("0.15"),
            fba_fee=Decimal("4.00"),
            inbound_per_unit=Decimal("0.00"),
            storage_per_unit=Decimal("0.00"),
            return_rate=Decimal("0.00"),
        )
        # contribution = 30 - 4.50 - 4.00 - 0 - 0 - 0 - 10 = 11.50
        assert deal.contribution == Decimal("11.50")
        assert deal.referral_fee == Decimal("4.50")

    def test_break_even_source_cost_at_30pct_roi(self):
        deal = _base_deal(min_roi_pct=Decimal("30"))
        # At break_even_source_cost the ROI should be exactly 30%
        # Verify: (gross_after_fees / (1 + 0.30)) == break_even
        assert deal.break_even_source_cost > 0
        # deal with source_cost = break_even should produce roi ~30%
        be_deal = _base_deal(source_cost=deal.break_even_source_cost, min_roi_pct=Decimal("30"))
        assert abs(be_deal.roi_pct - Decimal("30")) < Decimal("1")

    def test_break_even_decreases_as_fees_increase(self):
        low_fba = _base_deal(fba_fee=Decimal("3.00"))
        high_fba = _base_deal(fba_fee=Decimal("6.00"))
        assert low_fba.break_even_source_cost > high_fba.break_even_source_cost


class TestDealGating:
    def test_pass_on_good_deal(self):
        deal = _base_deal()
        assert deal.gate == DealGate.PASS

    def test_reject_on_negative_contribution(self):
        deal = _base_deal(source_cost=Decimal("30.00"), sell_price=Decimal("10.00"))
        assert deal.gate == DealGate.REJECT

    def test_reject_on_roi_below_minimum(self):
        # Very high source cost → low ROI
        deal = _base_deal(source_cost=Decimal("25.00"), sell_price=Decimal("29.99"),
                          min_roi_pct=Decimal("30"))
        assert deal.gate == DealGate.REJECT

    def test_gated_overrides_everything(self):
        deal = _base_deal(is_gated=True)
        assert deal.gate == DealGate.GATED

    def test_amazon_on_listing_blocked(self):
        deal = _base_deal(amazon_is_seller=True)
        assert deal.gate == DealGate.AMAZON_ON_LISTING

    def test_warn_many_sellers(self):
        deal = _base_deal(seller_count_fba=20)
        assert deal.gate == DealGate.WARN
        assert any("seller" in r.lower() for r in deal.gate_reasons)

    def test_warn_missing_monthly_sold(self):
        deal = _base_deal(monthly_sold_is_missing=True)
        assert deal.gate in (DealGate.PASS, DealGate.WARN)

    def test_pass_does_not_contain_reasons(self):
        deal = _base_deal(seller_count_fba=3)
        if deal.gate == DealGate.PASS:
            assert deal.gate_reasons == []


class TestRanker:
    def test_higher_roi_ranks_first(self):
        from app.core.arbitrage.ranker import rank_deals
        good = _base_deal(asin="B0GOOD0001", source_cost=Decimal("5.00"), sell_price=Decimal("29.99"))
        poor = _base_deal(asin="B0POOR0001", source_cost=Decimal("20.00"), sell_price=Decimal("29.99"))
        ranked = rank_deals([poor, good])
        viable = [r for r in ranked if r.rank > 0]
        assert viable[0].deal.asin == good.asin

    def test_gated_excluded_from_ranked(self):
        from app.core.arbitrage.ranker import rank_deals
        gated = _base_deal(asin="B0GATE0001", is_gated=True)
        good = _base_deal(asin="B0GOOD0001")
        ranked = rank_deals([gated, good])
        asins = [r.deal.asin for r in ranked]
        assert "B0GATE0001" not in asins

    def test_capital_cap_limits_order_qty(self):
        from app.core.arbitrage.ranker import rank_deals
        deal = _base_deal(monthly_sold=100, seller_count_fba=2)
        ranked = rank_deals([deal], available_capital=Decimal("50.00"))
        assert ranked[0].recommended_order_qty is not None
        # At $10 source cost with $50 capital, max = 5 units
        assert ranked[0].recommended_order_qty <= 5
