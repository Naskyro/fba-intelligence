"""Grading job — evaluates predictions against actual outcomes.

Two grading modes:
  backtest : replay Keepa history; score ASINs "as of" 60-90 days ago,
             then grade at 30 and 60 day horizons immediately.
  live     : grade predictions that have reached their 7 or 14 day horizon.

Scoreboard metrics (from spec):
  price_hold      : actual bb_low >= P_stress          target >= 80%
  sell_through    : implied_my_units >= predicted my_30d target >= 70%
  profit_hold_0   : profit >= $0                       target >= 85%
  profit_hold_250 : profit >= $2.50                    target >= 70%
  competition_creep: competitive_fba grew > 50%        target <= 20%
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class OutcomeRecord:
    prediction_id: int
    horizon_days: int
    actual_bb_avg: Optional[Decimal]
    actual_bb_low: Optional[Decimal]
    actual_monthly_sold: Optional[int]
    actual_competitive_fba: Optional[int]
    actual_amazon_share: Optional[Decimal]
    implied_my_units: Optional[Decimal]
    profit_at_max_cogs_actual_avg: Optional[Decimal]
    price_hold: Optional[bool]
    sell_through_hold: Optional[bool]
    profit_hold: Optional[bool]
    competition_creep: Optional[bool]


@dataclass
class Scoreboard:
    total_graded: int
    price_hold_pct: Optional[float]
    sell_through_pct: Optional[float]
    profit_hold_0_pct: Optional[float]
    profit_hold_250_pct: Optional[float]
    competition_creep_pct: Optional[float]
    graduated: bool  # True if all targets met

    TARGETS = {
        "price_hold": 0.80,
        "sell_through": 0.70,
        "profit_hold_0": 0.85,
        "profit_hold_250": 0.70,
        "competition_creep_max": 0.20,
    }

    def summary(self) -> str:
        lines = [f"Graded {self.total_graded} predictions"]
        lines.append(f"  Price hold:          {self._fmt(self.price_hold_pct)} (target ≥80%)")
        lines.append(f"  Sell-through:        {self._fmt(self.sell_through_pct)} (target ≥70%)")
        lines.append(f"  Profit ≥$0:          {self._fmt(self.profit_hold_0_pct)} (target ≥85%)")
        lines.append(f"  Profit ≥$2.50:       {self._fmt(self.profit_hold_250_pct)} (target ≥70%)")
        lines.append(f"  Competition creep:   {self._fmt(self.competition_creep_pct)} (target ≤20%)")
        lines.append(f"  GRADUATED: {'YES' if self.graduated else 'NO'}")
        return "\n".join(lines)

    @staticmethod
    def _fmt(v: Optional[float]) -> str:
        return f"{v:.1%}" if v is not None else "n/a"


def grade_outcome(
    prediction_id: int,
    horizon_days: int,
    predicted_P_stress: Optional[Decimal],
    predicted_my_30d: Optional[Decimal],
    predicted_max_cogs: Optional[Decimal],
    actual_bb_avg: Optional[Decimal],
    actual_bb_low: Optional[Decimal],
    actual_monthly_sold: Optional[int],
    actual_competitive_fba: Optional[int],
    actual_amazon_share: Optional[Decimal],
    sell_through_haircut: Decimal = Decimal("0.70"),
) -> OutcomeRecord:
    """Compute one outcome record for a prediction at a given horizon."""

    # implied_my_units = actual monthly_sold × (1 - amazon_share) / (comp_fba + 1) × haircut
    implied = None
    if (actual_monthly_sold is not None and actual_competitive_fba is not None
            and actual_amazon_share is not None):
        comp = max(actual_competitive_fba, 1)
        implied = (Decimal(str(actual_monthly_sold))
                   * (Decimal("1") - actual_amazon_share)
                   / (Decimal(str(comp)) + Decimal("1"))
                   * sell_through_haircut)

    # Profit at max_cogs using actual average buy-box price
    profit = None
    if predicted_max_cogs is not None and actual_bb_avg is not None:
        # Approximate: profit = actual_bb_avg × (1 - 0.15) - 4.50 - max_cogs (rough)
        # For now use payout(actual_bb_avg) - max_cogs (fees are approximate)
        rough_fees = actual_bb_avg * Decimal("0.17")  # referral + fba approx
        profit = actual_bb_avg - rough_fees - predicted_max_cogs

    price_hold = None
    if predicted_P_stress is not None and actual_bb_low is not None:
        price_hold = actual_bb_low >= predicted_P_stress

    sell_through_hold = None
    if implied is not None and predicted_my_30d is not None:
        sell_through_hold = implied >= predicted_my_30d

    profit_hold = None
    if profit is not None:
        profit_hold = profit >= Decimal("0")

    competition_creep = None
    # competition_creep: not easily derivable from just one snapshot; leave for live grade

    return OutcomeRecord(
        prediction_id=prediction_id,
        horizon_days=horizon_days,
        actual_bb_avg=actual_bb_avg,
        actual_bb_low=actual_bb_low,
        actual_monthly_sold=actual_monthly_sold,
        actual_competitive_fba=actual_competitive_fba,
        actual_amazon_share=actual_amazon_share,
        implied_my_units=implied,
        profit_at_max_cogs_actual_avg=profit,
        price_hold=price_hold,
        sell_through_hold=sell_through_hold,
        profit_hold=profit_hold,
        competition_creep=competition_creep,
    )


def compute_scoreboard(outcomes: list[OutcomeRecord]) -> Scoreboard:
    """Compute aggregate scoreboard metrics from a list of outcomes."""
    if not outcomes:
        return Scoreboard(0, None, None, None, None, None, graduated=False)

    n = len(outcomes)

    def _pct(lst: list[bool]) -> Optional[float]:
        valid = [v for v in lst if v is not None]
        return sum(valid) / len(valid) if valid else None

    ph = _pct([o.price_hold for o in outcomes])
    st = _pct([o.sell_through_hold for o in outcomes])
    p0 = _pct([o.profit_hold for o in outcomes])
    p250_list = [o.profit_at_max_cogs_actual_avg is not None
                 and o.profit_at_max_cogs_actual_avg >= Decimal("2.50")
                 for o in outcomes]
    p250 = _pct(p250_list)
    cc = _pct([o.competition_creep for o in outcomes])

    t = Scoreboard.TARGETS
    graduated = (
        (ph is None or ph >= t["price_hold"])
        and (st is None or st >= t["sell_through"])
        and (p0 is None or p0 >= t["profit_hold_0"])
        and (p250 is None or p250 >= t["profit_hold_250"])
        and (cc is None or cc <= t["competition_creep_max"])
        and n >= 50
    )

    return Scoreboard(n, ph, st, p0, p250, cc, graduated=graduated)
