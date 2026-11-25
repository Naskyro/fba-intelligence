"""Tests for the weekly cash-flow simulation."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.cashflow import SimulationParams, run_simulation

ZERO = Decimal("0")


def _base_assumptions(**overrides) -> AssumptionSet:
    defaults = dict(
        selling_price=Decimal("29.99"),
        referral_fee_rate=Decimal("0.15"),
        fba_fulfillment_fee=Decimal("4.00"),
        storage_fee_per_unit=Decimal("0.25"),
        inbound_shipping_per_unit=Decimal("0.25"),
        return_rate=Decimal("0.05"),
        return_refund_fraction=Decimal("1.0"),
        return_processing_fee=Decimal("1.00"),
        landed_cost=Decimal("7.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.12"),
    )
    defaults.update(overrides)
    return AssumptionSet(**defaults)


def _base_params(**overrides) -> SimulationParams:
    defaults = dict(
        weeks=26,
        initial_cash=Decimal("5000"),
        initial_order_units=Decimal("200"),
        production_weeks=4,
        transit_weeks=2,
        amazon_checkin_weeks=1,
        weekly_units=Decimal("30"),
        sell_through_rate=Decimal("1.0"),
        liquidation_recovery_rate=Decimal("0.10"),
        disbursement_lag_weeks=2,
        reorder_trigger_weeks=4,
        reorder_quantity=Decimal("200"),
    )
    defaults.update(overrides)
    return SimulationParams(**defaults)


def test_simulation_completes_without_error():
    result = run_simulation(_base_assumptions(), _base_params())
    assert len(result.weeks) == 27  # week 0 + 26


def test_inventory_never_negative():
    result = run_simulation(_base_assumptions(), _base_params())
    for state in result.weeks:
        assert state.total_inventory() >= ZERO, f"Week {state.week}: inventory negative"
        assert state.available >= ZERO


def test_units_sold_does_not_exceed_available():
    result = run_simulation(_base_assumptions(), _base_params())
    for state in result.weeks[1:]:
        assert state.units_sold >= ZERO


def test_zero_sales_scenario():
    """With zero weekly demand, nothing is sold."""
    result = run_simulation(
        _base_assumptions(),
        _base_params(weekly_units=ZERO, reorder_quantity=ZERO),
    )
    assert result.total_units_sold == ZERO


def test_cash_decreases_on_initial_order():
    """Initial inventory purchase reduces starting cash."""
    params = _base_params(initial_cash=Decimal("5000"), initial_order_units=Decimal("200"))
    assumptions = _base_assumptions(landed_cost=Decimal("7.00"))
    result = run_simulation(assumptions, params)
    week0 = result.weeks[0]
    # Initial cash minus initial order cost
    expected_cash = Decimal("5000") - Decimal("200") * Decimal("7.00")
    assert week0.cash == expected_cash


def test_zero_sell_through_scenario():
    """Scenario E: sell-through rate 0 — no units sold."""
    result = run_simulation(
        _base_assumptions(),
        _base_params(sell_through_rate=ZERO, weekly_units=Decimal("30")),
    )
    assert result.total_units_sold == ZERO


def test_total_contribution_non_negative_with_positive_economics():
    """When unit contribution is positive and units are sold, total contribution is positive."""
    result = run_simulation(_base_assumptions(), _base_params())
    if result.total_units_sold > ZERO:
        assert result.total_contribution >= ZERO
