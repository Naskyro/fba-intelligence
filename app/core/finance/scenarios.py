"""Financial scenario definitions and evaluation engine.

Scenarios A–E are pure transformations of a base AssumptionSet.
Each scenario is independently evaluated by the unit-economics engine,
so results are always traceable to a specific versioned assumption set.

Scenario definitions (approved in the implementation plan):
  A – Base case (assumptions as supplied)
  B – Pessimistic: price −15%, TACoS +5pp, return rate +5pp
  C – Optimistic: price +10%, TACoS −3pp, return rate −3pp
  D – Zero sales / full write-off stress test
  E – Zero liquidation recovery: sell-through 0%, liquidation recovery 0%
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum
from typing import Optional

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.gates import GateReport, evaluate_gates
from app.core.finance.unit_economics import UnitEconomicsResult, compute_unit_economics


class ScenarioID(str, Enum):
    A_BASE = "A_BASE"
    B_PESSIMISTIC = "B_PESSIMISTIC"
    C_OPTIMISTIC = "C_OPTIMISTIC"
    D_ZERO_SALES = "D_ZERO_SALES"
    E_ZERO_LIQUIDATION = "E_ZERO_LIQUIDATION"


SCENARIO_LABELS = {
    ScenarioID.A_BASE: "A — Base case",
    ScenarioID.B_PESSIMISTIC: "B — Pessimistic",
    ScenarioID.C_OPTIMISTIC: "C — Optimistic",
    ScenarioID.D_ZERO_SALES: "D — Zero sales / full write-off",
    ScenarioID.E_ZERO_LIQUIDATION: "E — Zero sell-through / zero liquidation recovery",
}


def _apply_scenario(base: AssumptionSet, scenario_id: ScenarioID) -> AssumptionSet:
    """Return a modified AssumptionSet for the given scenario."""
    if scenario_id == ScenarioID.A_BASE:
        return base

    if scenario_id == ScenarioID.B_PESSIMISTIC:
        new_price = base.selling_price * Decimal("0.85")
        new_return = min(base.return_rate + Decimal("0.05"), Decimal("1"))
        if base.advertising_mode == AdvertisingMode.DIRECT_TACOS:
            new_tacos = min(base.tacos_rate + Decimal("0.05"), Decimal("1"))
            return replace(base, selling_price=new_price, return_rate=new_return, tacos_rate=new_tacos)
        else:
            # Increase CPC by 20% in derived mode as a pessimistic proxy
            new_cpc = base.cpc * Decimal("1.20")
            return replace(base, selling_price=new_price, return_rate=new_return, cpc=new_cpc)

    if scenario_id == ScenarioID.C_OPTIMISTIC:
        new_price = base.selling_price * Decimal("1.10")
        new_return = max(base.return_rate - Decimal("0.03"), Decimal("0"))
        if base.advertising_mode == AdvertisingMode.DIRECT_TACOS:
            new_tacos = max(base.tacos_rate - Decimal("0.03"), Decimal("0"))
            return replace(base, selling_price=new_price, return_rate=new_return, tacos_rate=new_tacos)
        else:
            new_cpc = base.cpc * Decimal("0.85")
            return replace(base, selling_price=new_price, return_rate=new_return, cpc=new_cpc)

    if scenario_id == ScenarioID.D_ZERO_SALES:
        # Zero expected monthly units, zero revenue.
        # Selling price set to zero forces the engine to handle the edge case.
        return replace(
            base,
            selling_price=Decimal("0"),
            expected_monthly_units=Decimal("0"),
        )

    if scenario_id == ScenarioID.E_ZERO_LIQUIDATION:
        # Treat as full sell-through failure: same unit economics but
        # used by the cash-flow simulation with zero sell-through rate.
        # For unit-economics purposes this is the same as the base case
        # but tagged separately so the cash-flow engine can distinguish it.
        return replace(base)  # unit econ unchanged; cash-flow handles liquidation=0

    raise ValueError(f"Unknown scenario: {scenario_id}")  # noqa: TRY003


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: ScenarioID
    label: str
    base_assumption_version_id: str
    scenario_assumption_version_id: str
    economics: UnitEconomicsResult
    gate_report: GateReport


@dataclass(frozen=True)
class ScenarioSuiteResult:
    """Results for all five scenarios evaluated from a single base assumption set."""
    base_assumption_version_id: str
    scenarios: tuple[ScenarioResult, ...]

    def get(self, scenario_id: ScenarioID) -> Optional[ScenarioResult]:
        for s in self.scenarios:
            if s.scenario_id == scenario_id:
                return s
        return None


def evaluate_scenario(
    base: AssumptionSet,
    scenario_id: ScenarioID,
) -> ScenarioResult:
    """Evaluate a single scenario against the base AssumptionSet."""
    scenario_assumptions = _apply_scenario(base, scenario_id)
    economics = compute_unit_economics(scenario_assumptions)
    gate_report = evaluate_gates(economics, scenario_assumptions)
    return ScenarioResult(
        scenario_id=scenario_id,
        label=SCENARIO_LABELS[scenario_id],
        base_assumption_version_id=base.version_id,
        scenario_assumption_version_id=scenario_assumptions.version_id,
        economics=economics,
        gate_report=gate_report,
    )


def evaluate_all_scenarios(base: AssumptionSet) -> ScenarioSuiteResult:
    """Evaluate all five standard scenarios and return a suite result."""
    results = tuple(
        evaluate_scenario(base, sid) for sid in ScenarioID
    )
    return ScenarioSuiteResult(
        base_assumption_version_id=base.version_id,
        scenarios=results,
    )
