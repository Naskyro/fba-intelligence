"""Offline tests for the Keepa parser.

All tests use synthetic fixtures from tests/fixtures/keepa/synthetic_products.py.
No live API calls are made.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.providers.keepa.parser import (
    KEEPA_EPOCH_OFFSET,
    SENTINEL_MISSING,
    HistoryPoint,
    keepa_time_to_utc,
    parse_history_array,
    parse_product,
    utc_to_keepa_time,
)
from tests.fixtures.keepa.synthetic_products import (
    SYNTHETIC_INVALID_PRODUCT,
    SYNTHETIC_NO_MONTHLY_SOLD,
    SYNTHETIC_OOS_PERIODS,
    SYNTHETIC_STANDARD_PRODUCT,
    SYNTHETIC_VARIATION_PARENT,
)


# ── Timestamp conversion ──────────────────────────────────────────────────────

def test_keepa_time_zero_converts_to_epoch():
    """keepa_time=0 → Unix seconds = KEEPA_EPOCH_OFFSET × 60."""
    result = keepa_time_to_utc(0)
    expected_unix = KEEPA_EPOCH_OFFSET * 60
    assert result == datetime.fromtimestamp(expected_unix, tz=timezone.utc)


def test_keepa_time_roundtrip():
    """Converting to UTC and back should return the original keepa_time."""
    kt = 870_112
    dt = keepa_time_to_utc(kt)
    assert utc_to_keepa_time(dt) == kt


def test_keepa_time_known_value():
    """870112 keepa minutes → approximately 2012-08-27 UTC (verified against epoch offset)."""
    # (870_112 + 21_564_000) * 60 = 1_346_046_720 Unix seconds → 2012-08-27
    dt = keepa_time_to_utc(870_112)
    assert dt.year == 2012
    assert dt.month == 8
    assert dt.tzinfo is not None


def test_keepa_time_is_utc():
    dt = keepa_time_to_utc(870_200)
    assert dt.tzinfo == timezone.utc


# ── History array parsing ─────────────────────────────────────────────────────

def test_parse_empty_history_array():
    assert parse_history_array([]) == []


def test_parse_odd_length_history_array():
    """Odd-length array returns empty (malformed)."""
    assert parse_history_array([870_112, 2999, 870_200]) == []


def test_parse_simple_pair():
    pts = parse_history_array([870_112, 2999])
    assert len(pts) == 1
    assert pts[0].keepa_time == 870_112
    assert pts[0].value == 2999
    assert pts[0].is_missing is False


def test_parse_sentinel_minus_one_is_missing():
    pts = parse_history_array([870_112, -1])
    assert len(pts) == 1
    assert pts[0].is_missing is True
    assert pts[0].value is None


def test_parse_zero_is_not_missing():
    """Zero is a real value, not the missing sentinel."""
    pts = parse_history_array([870_112, 0])
    assert pts[0].is_missing is False
    assert pts[0].value == 0


def test_parse_multiple_points_preserves_order():
    raw = [870_112, 2999, 870_200, 2899, 870_300, 3099]
    pts = parse_history_array(raw)
    assert len(pts) == 3
    assert [p.value for p in pts] == [2999, 2899, 3099]


def test_parse_history_timestamps_are_utc():
    pts = parse_history_array([870_112, 2999])
    assert pts[0].event_utc.tzinfo == timezone.utc


def test_parse_oos_periods_in_history():
    """The OOS fixture has sentinel -1 periods in the Amazon price history."""
    product = parse_product(SYNTHETIC_OOS_PERIODS)
    missing_pts = [p for p in product.price_amazon_history if p.is_missing]
    present_pts = [p for p in product.price_amazon_history if not p.is_missing]
    assert len(missing_pts) >= 1, "Expected at least one OOS period"
    assert len(present_pts) >= 2, "Expected at least two in-stock periods"


# ── Product parsing ───────────────────────────────────────────────────────────

class TestParseStandardProduct:
    def setup_method(self):
        self.product = parse_product(SYNTHETIC_STANDARD_PRODUCT)

    def test_asin(self):
        assert self.product.asin == "B0SYNTHETIC1"

    def test_product_type(self):
        assert self.product.product_type == 0

    def test_title(self):
        assert self.product.title is not None
        assert "SYNTHETIC" in self.product.title

    def test_brand(self):
        assert self.product.brand == "SyntheticBrand"

    def test_root_category(self):
        assert self.product.root_category == 553_560

    def test_package_dimensions_parsed(self):
        assert self.product.package_length_mm == 250
        assert self.product.package_width_mm == 150
        assert self.product.package_height_mm == 80

    def test_package_weight_parsed(self):
        assert self.product.package_weight_g == 450

    def test_fba_fee_parsed(self):
        assert self.product.fba_pick_pack_fee_cents == 399

    def test_referral_fee_percent(self):
        assert self.product.referral_fee_percent == 15

    def test_monthly_sold_present(self):
        assert self.product.monthly_sold == 150
        assert self.product.monthly_sold_is_missing is False

    def test_return_rate_low(self):
        assert self.product.return_rate_flag == 2

    def test_price_history_parsed(self):
        assert len(self.product.price_amazon_history) == 3

    def test_sales_rank_history_parsed(self):
        assert len(self.product.sales_rank_history) == 3

    def test_review_count_history_parsed(self):
        assert len(self.product.review_count_history) == 3

    def test_no_parse_warnings(self):
        assert self.product.parse_warnings == []

    def test_is_not_variation_parent(self):
        assert self.product.is_variation_parent is False


class TestParseNoMonthlySold:
    def setup_method(self):
        self.product = parse_product(SYNTHETIC_NO_MONTHLY_SOLD)

    def test_monthly_sold_is_none(self):
        assert self.product.monthly_sold is None

    def test_monthly_sold_is_missing_flag(self):
        assert self.product.monthly_sold_is_missing is True


class TestParseVariationParent:
    def setup_method(self):
        self.product = parse_product(SYNTHETIC_VARIATION_PARENT)

    def test_product_type_is_5(self):
        assert self.product.product_type == 5

    def test_is_variation_parent(self):
        assert self.product.is_variation_parent is True

    def test_no_package_dimensions(self):
        assert self.product.package_length_mm is None
        assert self.product.package_weight_g is None


class TestParseInvalidProduct:
    def setup_method(self):
        self.product = parse_product(SYNTHETIC_INVALID_PRODUCT)

    def test_product_type_invalid(self):
        assert self.product.product_type == 4

    def test_title_is_none(self):
        assert self.product.title is None


# ── Snapshot hash ──────────────────────────────────────────────────────────────

def test_snapshot_hash_deterministic():
    p1 = parse_product(SYNTHETIC_STANDARD_PRODUCT)
    p2 = parse_product(SYNTHETIC_STANDARD_PRODUCT)
    assert p1.snapshot_hash() == p2.snapshot_hash()


def test_snapshot_hash_differs_across_products():
    p1 = parse_product(SYNTHETIC_STANDARD_PRODUCT)
    p2 = parse_product(SYNTHETIC_NO_MONTHLY_SOLD)
    assert p1.snapshot_hash() != p2.snapshot_hash()


# ── Token accounting ──────────────────────────────────────────────────────────

def test_budget_reserve_and_confirm():
    from app.providers.keepa.token_accounting import BudgetLedger
    ledger = BudgetLedger(total_budget=100)
    res_id = ledger.reserve(5, "test")
    assert ledger.conservative_used == 5
    ledger.confirm(res_id, 3)
    assert ledger.confirmed_consumed == 3
    assert ledger.total_reserved == 0


def test_budget_exceeds_cap():
    from app.providers.keepa.token_accounting import BudgetExceededError, BudgetLedger
    ledger = BudgetLedger(total_budget=10)
    with pytest.raises(BudgetExceededError):
        ledger.reserve(11, "too big")


def test_budget_uncertain_after_failure():
    from app.providers.keepa.token_accounting import BudgetLedger
    ledger = BudgetLedger(total_budget=100)
    res_id = ledger.reserve(5, "maybe failed")
    ledger.release_uncertain(res_id, max_possible_tokens=5)
    assert ledger.uncertain_consumed == 5
    assert ledger.total_reserved == 0


def test_budget_available_decreases_conservatively():
    from app.providers.keepa.token_accounting import BudgetLedger
    ledger = BudgetLedger(total_budget=100)
    res1 = ledger.reserve(10, "req1")
    ledger.confirm(res1, 8)
    res2 = ledger.reserve(5, "req2")
    ledger.release_uncertain(res2, max_possible_tokens=5)
    # confirmed=8, uncertain=5, reserved=0
    assert ledger.conservative_used == 13
    assert ledger.available == 87


def test_live_mode_blocked_without_key():
    from app.providers.keepa.token_accounting import BudgetLedger, LiveModeDisabledError
    from app.providers.keepa.client import KeepaClient
    from unittest.mock import patch
    ledger = BudgetLedger(total_budget=100)
    with patch("app.providers.keepa.client.get_settings") as mock_settings:
        mock_settings.return_value.keepa_live_permitted = False
        mock_settings.return_value.keepa_has_credentials = False
        mock_settings.return_value.keepa_live_mode = False
        mock_settings.return_value.keepa_token_budget = 0
        client = KeepaClient(ledger)
        with pytest.raises(LiveModeDisabledError):
            client._check_live_permitted()
