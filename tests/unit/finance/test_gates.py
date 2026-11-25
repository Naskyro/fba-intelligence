"""Tests for financial gates."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.finance.assumptions import AssumptionSet, AdvertisingMode
from app.core.finance.gates import GateState, evaluate_gates
from app.core.finance.unit_economics import compute_unit_economics
from tests.fixtures.finance.golden_examples import (
    GOLDEN_1_ASSUMPTIONS,
    GOLDEN_4_ASSUMPTIONS,
    GOLDEN_5_ASSUMPTIONS,
)


def _eval(assumptions: AssumptionSet):
    result = compute_unit_economics(assumptions)
    return evaluate_gates(result, assumptions)


def test_golden_1_passes_contribution_gates():
    report = _eval(GOLDEN_1_ASSUMPTIONS)
    r1 = next(o for o in report.outcomes if o.rule_id == "R1")
    assert r1.state in (GateState.PASS, GateState.WARN)


def test_golden_4_rejects_negative_contribution():
    report = _eval(GOLDEN_4_ASSUMPTIONS)
    assert report.rejected is True
    r2 = next(o for o in report.outcomes if o.rule_id == "R2")
    assert r2.state == GateState.REJECT


def test_golden_5_passes_minimum_margin():
    report = _eval(GOLDEN_5_ASSUMPTIONS)
    r1 = next(o for o in report.outcomes if o.rule_id == "R1")
    assert r1.state == GateState.PASS


def test_blocked_when_max_launch_capital_unconfigured():
    a = AssumptionSet(
        selling_price=Decimal("29.99"),
        landed_cost=Decimal("7.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.12"),
        max_launch_capital=None,  # unconfigured
    )
    report = _eval(a)
    b1 = next(o for o in report.outcomes if o.rule_id == "B1")
    assert b1.state == GateState.BLOCKED_UNCONFIGURED


def test_blocked_when_all_limits_unconfigured():
    a = AssumptionSet(
        selling_price=Decimal("29.99"),
        landed_cost=Decimal("7.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.12"),
        max_launch_capital=None,
        validation_loss_budget=None,
        max_adverse_scenario_loss=None,
    )
    report = _eval(a)
    blocked_rules = [o for o in report.outcomes if o.state == GateState.BLOCKED_UNCONFIGURED]
    assert len(blocked_rules) >= 3


def test_invalid_input_zero_price():
    a = AssumptionSet(selling_price=Decimal("0"))
    result = compute_unit_economics(a)
    report = evaluate_gates(result, a)
    r0 = next(o for o in report.outcomes if o.rule_id == "R0")
    assert r0.state == GateState.INVALID_INPUT
    assert report.overall_state == GateState.INVALID_INPUT


def test_warn_high_return_rate():
    a = AssumptionSet(
        selling_price=Decimal("29.99"),
        return_rate=Decimal("0.20"),
        landed_cost=Decimal("7.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.10"),
    )
    report = _eval(a)
    w1 = next((o for o in report.outcomes if o.rule_id == "W1"), None)
    assert w1 is not None
    assert w1.state == GateState.WARN


def test_overall_state_prioritizes_reject_over_warn():
    a = GOLDEN_4_ASSUMPTIONS  # negative contribution → reject
    report = _eval(a)
    assert report.overall_state == GateState.REJECT
