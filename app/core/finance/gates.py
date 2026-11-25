"""Financial rejection gates and warnings.

Each gate rule evaluates a UnitEconomicsResult (and sometimes an AssumptionSet)
and returns a GateOutcome.

Gate states
-----------
  PASS                   – requirement met
  WARN                   – requirement met with caveats
  REJECT                 – requirement not met; investment not recommended
  BLOCKED_UNCONFIGURED   – a required limit is not set; cannot evaluate
  INVALID_INPUT          – the input data is invalid; result is unusable
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional

from app.core.finance.assumptions import AssumptionSet
from app.core.finance.unit_economics import UnitEconomicsResult


class GateState(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    REJECT = "REJECT"
    BLOCKED_UNCONFIGURED = "BLOCKED_UNCONFIGURED"
    INVALID_INPUT = "INVALID_INPUT"


@dataclass(frozen=True)
class GateOutcome:
    rule_id: str
    state: GateState
    message: str
    value: Optional[Decimal] = None
    threshold: Optional[Decimal] = None


@dataclass(frozen=True)
class GateReport:
    outcomes: tuple[GateOutcome, ...]

    @property
    def overall_state(self) -> GateState:
        """Worst state across all rules."""
        priority = [
            GateState.INVALID_INPUT,
            GateState.REJECT,         # a rejected product is rejected regardless of unconfigured limits
            GateState.BLOCKED_UNCONFIGURED,
            GateState.WARN,
            GateState.PASS,
        ]
        for state in priority:
            if any(o.state == state for o in self.outcomes):
                return state
        return GateState.PASS

    @property
    def rejected(self) -> bool:
        return self.overall_state in (GateState.REJECT, GateState.INVALID_INPUT)

    @property
    def blocked(self) -> bool:
        return self.overall_state == GateState.BLOCKED_UNCONFIGURED


def evaluate_gates(
    result: UnitEconomicsResult,
    assumptions: AssumptionSet,
) -> GateReport:
    """Evaluate all configured financial gates and return a GateReport."""
    outcomes: list[GateOutcome] = []

    # R0 – Input validity
    if not result.valid:
        outcomes.append(GateOutcome(
            rule_id="R0",
            state=GateState.INVALID_INPUT,
            message=f"Invalid input: {'; '.join(result.warnings)}",
        ))
        return GateReport(outcomes=tuple(outcomes))

    # R1 – Minimum contribution margin
    if result.contribution_margin is None:
        outcomes.append(GateOutcome(
            rule_id="R1",
            state=GateState.INVALID_INPUT,
            message="Contribution margin cannot be computed (selling_price is zero).",
        ))
    else:
        margin = result.contribution_margin
        min_margin = assumptions.minimum_contribution_margin
        target_margin = assumptions.target_contribution_margin
        if margin < min_margin:
            outcomes.append(GateOutcome(
                rule_id="R1",
                state=GateState.REJECT,
                message=(
                    f"Contribution margin {margin:.1%} is below minimum threshold {min_margin:.1%}."
                ),
                value=margin,
                threshold=min_margin,
            ))
        elif margin < target_margin:
            outcomes.append(GateOutcome(
                rule_id="R1",
                state=GateState.WARN,
                message=(
                    f"Contribution margin {margin:.1%} is below target {target_margin:.1%} "
                    f"but above minimum {min_margin:.1%}."
                ),
                value=margin,
                threshold=target_margin,
            ))
        else:
            outcomes.append(GateOutcome(
                rule_id="R1",
                state=GateState.PASS,
                message=f"Contribution margin {margin:.1%} meets target {target_margin:.1%}.",
                value=margin,
                threshold=target_margin,
            ))

    # R2 – Positive contribution
    if result.contribution < Decimal("0"):
        outcomes.append(GateOutcome(
            rule_id="R2",
            state=GateState.REJECT,
            message=(
                f"Contribution is negative (${result.contribution:.2f} per unit). "
                "Every unit sold loses money."
            ),
            value=result.contribution,
        ))
    else:
        outcomes.append(GateOutcome(
            rule_id="R2",
            state=GateState.PASS,
            message=f"Contribution is positive (${result.contribution:.2f} per unit).",
            value=result.contribution,
        ))

    # R3 – Positive pre-advertising contribution
    if result.pre_ad_contribution < Decimal("0"):
        outcomes.append(GateOutcome(
            rule_id="R3",
            state=GateState.REJECT,
            message=(
                f"Pre-advertising contribution is negative "
                f"(${result.pre_ad_contribution:.2f}). "
                "Product cannot break even even with zero advertising."
            ),
            value=result.pre_ad_contribution,
        ))
    else:
        outcomes.append(GateOutcome(
            rule_id="R3",
            state=GateState.PASS,
            message=(
                f"Pre-advertising contribution is positive "
                f"(${result.pre_ad_contribution:.2f})."
            ),
            value=result.pre_ad_contribution,
        ))

    # W1 – Return rate warning
    if assumptions.return_rate >= Decimal("0.15"):
        outcomes.append(GateOutcome(
            rule_id="W1",
            state=GateState.WARN,
            message=(
                f"Return rate is {assumptions.return_rate:.1%}, which is high for most FBA "
                "categories.  Verify category-specific return patterns."
            ),
            value=assumptions.return_rate,
        ))

    # W2 – TACoS warning (direct mode only)
    from app.core.finance.assumptions import AdvertisingMode
    if assumptions.advertising_mode == AdvertisingMode.DIRECT_TACOS:
        if assumptions.tacos_rate >= Decimal("0.20"):
            outcomes.append(GateOutcome(
                rule_id="W2",
                state=GateState.WARN,
                message=(
                    f"TACoS is {assumptions.tacos_rate:.1%}. "
                    "High advertising spend reduces contribution materially."
                ),
                value=assumptions.tacos_rate,
            ))

    # B1 – Capital limit gate (blocked when unconfigured)
    if assumptions.max_launch_capital is None:
        outcomes.append(GateOutcome(
            rule_id="B1",
            state=GateState.BLOCKED_UNCONFIGURED,
            message=(
                "max_launch_capital is not configured. "
                "Purchase-readiness gate cannot be evaluated. "
                "Set the limit before making a capital commitment."
            ),
        ))

    # B2 – Adverse-scenario loss gate (blocked when unconfigured)
    if assumptions.max_adverse_scenario_loss is None:
        outcomes.append(GateOutcome(
            rule_id="B2",
            state=GateState.BLOCKED_UNCONFIGURED,
            message=(
                "max_adverse_scenario_loss is not configured. "
                "Scenario-loss gate cannot be evaluated."
            ),
        ))

    # B3 – Validation-loss budget (blocked when unconfigured)
    if assumptions.validation_loss_budget is None:
        outcomes.append(GateOutcome(
            rule_id="B3",
            state=GateState.BLOCKED_UNCONFIGURED,
            message=(
                "validation_loss_budget is not configured. "
                "Research-spend gate cannot be evaluated."
            ),
        ))

    return GateReport(outcomes=tuple(outcomes))
