"""Tests for pricing recommendations and Seller Amp deep links."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from decimal import Decimal

import pytest

from app.core.arbitrage.pricing import analyze_buybox_history
from app.providers.seller_amp.links import build_sas_url, build_sas_search_url
from app.providers.amazon_sp.eligibility import EligibilityStatus, check_eligibility


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_history(prices_cents: list[int], days_ago_start: int = 90):
    """Build a minimal list of HistoryPoint-like objects for testing."""
    from app.providers.keepa.parser import HistoryPoint, keepa_time_to_utc, utc_to_keepa_time
    now = datetime.now(timezone.utc)
    points = []
    n = len(prices_cents)
    for i, price in enumerate(prices_cents):
        dt = now - timedelta(days=days_ago_start - int(i * days_ago_start / max(n - 1, 1)))
        kt = utc_to_keepa_time(dt)
        is_missing = price == -1
        points.append(HistoryPoint(
            keepa_time=kt,
            event_utc=dt,
            value=None if is_missing else price,
            is_missing=is_missing,
        ))
    return points


# ── Pricing tests ─────────────────────────────────────────────────────────────

class TestAnalyzeBuyboxHistory:
    def test_no_history_returns_none_recommendation(self):
        result = analyze_buybox_history("B00TEST", [])
        assert result.recommended_price is None
        assert not result.has_sufficient_history

    def test_single_point_gives_recommendation(self):
        pts = _make_history([2999])
        result = analyze_buybox_history("B00TEST", pts)
        assert result.recommended_price is not None
        # Should be just below $29.99 = $29.98
        assert result.recommended_price == Decimal("29.98")

    def test_recommended_is_min_current_and_median(self):
        # Current (most recent) = $35, median = $30 → recommend $29.99
        pts = _make_history([3000, 3000, 3000, 3500])
        result = analyze_buybox_history("B00TEST", pts)
        # min(3500, 3000) - 1 = 2999 cents = $29.99
        assert result.recommended_price == Decimal("29.99")

    def test_oos_points_excluded_from_analysis(self):
        pts = _make_history([3000, -1, -1, 3100])
        result = analyze_buybox_history("B00TEST", pts)
        assert result.current_buybox_cents is not None
        assert result.current_buybox_cents > 0

    def test_all_oos_returns_none(self):
        pts = _make_history([-1, -1, -1])
        result = analyze_buybox_history("B00TEST", pts)
        assert result.recommended_price is None

    def test_volatile_flag_on_high_cv(self):
        # Wide spread: $10 to $50 → CV will be high
        pts = _make_history([1000, 5000, 1000, 5000, 1000, 5000, 1000, 5000, 1000, 5000, 1000, 5000])
        result = analyze_buybox_history("B00TEST", pts)
        assert result.is_price_volatile is True

    def test_stable_prices_not_volatile(self):
        pts = _make_history([2990, 2999, 3001, 2998, 3002, 2995, 3000, 2997, 3003, 2996])
        result = analyze_buybox_history("B00TEST", pts)
        assert result.is_price_volatile is False

    def test_roi_adjustment_raises_price(self):
        """When source_cost is high, recommended price should be raised to meet min ROI."""
        pts = _make_history([2000])  # $20.00 current buy box
        result = analyze_buybox_history(
            "B00TEST",
            pts,
            source_cost=Decimal("18.00"),  # very high source cost
            min_roi_pct=Decimal("30"),
            fba_fee=Decimal("4.00"),
            referral_fee_rate=Decimal("0.15"),
        )
        # Recommended price must be high enough to yield 30% ROI
        assert result.recommended_price is not None
        assert "raised" in result.recommended_price_rationale.lower()

    def test_sufficient_history_threshold(self):
        pts = _make_history([3000] * 15)
        result = analyze_buybox_history("B00TEST", pts)
        assert result.has_sufficient_history is True

    def test_insufficient_history_below_threshold(self):
        pts = _make_history([3000] * 5)
        result = analyze_buybox_history("B00TEST", pts)
        assert result.has_sufficient_history is False


# ── Seller Amp link tests ─────────────────────────────────────────────────────

class TestSellerAmpLinks:
    def test_basic_url_contains_asin(self):
        url = build_sas_url("B00TEST0001")
        assert "asin=B00TEST0001" in url

    def test_cost_price_included(self):
        url = build_sas_url("B00TEST0001", source_cost=Decimal("10.00"))
        assert "sas_cost_price=10.00" in url

    def test_sell_price_included(self):
        url = build_sas_url("B00TEST0001", sell_price=Decimal("29.99"))
        assert "sas_sale_price=29.99" in url

    def test_source_url_included(self):
        url = build_sas_url("B00TEST0001", source_url="https://walmart.com/ip/12345")
        assert "source_url=" in url

    def test_integration_token_included(self):
        url = build_sas_url("B00TEST0001", integration_token="MYTOKEN123")
        assert "tp_integration_token=MYTOKEN123" in url

    def test_no_token_when_absent(self):
        url = build_sas_url("B00TEST0001")
        assert "tp_integration_token" not in url

    def test_non_us_marketplace_adds_country(self):
        url = build_sas_url("B00TEST0001", marketplace="amazon.co.uk")
        assert "marketplace=GB" in url

    def test_us_marketplace_no_override(self):
        url = build_sas_url("B00TEST0001", marketplace="amazon.com")
        assert "marketplace=" not in url

    def test_search_url_uses_search_term(self):
        url = build_sas_search_url("0123456789012")
        assert "search_term=0123456789012" in url
        assert "asin=" not in url

    def test_url_starts_with_sas_base(self):
        url = build_sas_url("B00TEST0001")
        assert url.startswith("https://sas.selleramp.com/sas/lookup")


# ── Eligibility stub tests ─────────────────────────────────────────────────────

class TestEligibilityStub:
    def test_returns_unknown_without_credentials(self):
        # Settings have no SP-API credentials in test environment
        result = check_eligibility("B00TEST0001")
        assert result.status == EligibilityStatus.UNKNOWN
        assert result.checked_live is False

    def test_unknown_result_has_helpful_message(self):
        result = check_eligibility("B00TEST0001")
        assert len(result.reasons) > 0
        assert any("SP-API" in r or "credentials" in r.lower() for r in result.reasons)

    def test_unknown_does_not_claim_eligible(self):
        result = check_eligibility("B00TEST0001")
        assert result.status != EligibilityStatus.ELIGIBLE

    def test_asin_preserved_in_result(self):
        result = check_eligibility("B07XYZTEST")
        assert result.asin == "B07XYZTEST"
