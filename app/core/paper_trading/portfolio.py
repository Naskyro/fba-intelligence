"""$1,000 paper-trading portfolio — virtual buys, daily P&L, 2-week simulation.

All state is persisted to digests/portfolio.json so the daily runner can
update it without a database connection.  Every field is append-only so
the full history is preserved for the final report.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

REPO      = Path(__file__).resolve().parents[4]
PORT_FILE = REPO / "digests" / "portfolio.json"

STARTING_BUDGET  = Decimal("1000.00")
MAX_POSITION_PCT = Decimal("0.20")   # never put >20% of remaining budget in one ASIN
MIN_ROI          = Decimal("0.30")   # 30% minimum ROI to enter a position
SELL_DAYS        = 30                # assume full sell-through in 30 days (paper trade)
CENT             = Decimal("0.01")


@dataclass
class Position:
    asin:         str
    title:        str
    category:     str
    buy_date:     str           # ISO date string
    source:       str           # "walmart" | "estimated"
    source_cost:  float         # price we "paid" per unit
    sell_price:   float         # Amazon BB price at buy date
    qty:          int
    fees:         float         # total fees per unit at sell_price
    payout:       float         # sell_price - fees per unit
    roi_pct:      float         # (payout - source_cost) / source_cost * 100
    max_cogs:     float
    status:       str = "open"  # open | closed | expired
    close_date:   Optional[str] = None
    close_price:  Optional[float] = None
    realized_pnl: Optional[float] = None
    notes:        str = ""

    @property
    def total_cost(self) -> Decimal:
        return Decimal(str(self.source_cost * self.qty)).quantize(CENT, ROUND_HALF_UP)

    @property
    def unrealized_pnl(self) -> Decimal:
        profit_per = Decimal(str(self.payout - self.source_cost))
        return (profit_per * self.qty).quantize(CENT, ROUND_HALF_UP)


@dataclass
class Portfolio:
    start_date:  str = field(default_factory=lambda: date.today().isoformat())
    end_date:    str = ""       # set when experiment ends
    budget_start: float = float(STARTING_BUDGET)
    budget_remaining: float = float(STARTING_BUDGET)
    positions:   list[Position] = field(default_factory=list)
    daily_snapshots: list[dict] = field(default_factory=list)   # date -> summary
    skipped:     list[dict] = field(default_factory=list)       # candidates we passed on

    # ── Persistence ─────────────────────────────────────────────────────────
    @classmethod
    def load(cls) -> "Portfolio":
        if PORT_FILE.exists():
            raw = json.loads(PORT_FILE.read_text(encoding="utf-8"))
            positions = [Position(**p) for p in raw.pop("positions", [])]
            port = cls(**raw)
            port.positions = positions
            return port
        return cls()

    def save(self) -> None:
        PORT_FILE.parent.mkdir(exist_ok=True)
        data = {
            "start_date": self.start_date,
            "end_date":   self.end_date,
            "budget_start": self.budget_start,
            "budget_remaining": self.budget_remaining,
            "positions":  [asdict(p) for p in self.positions],
            "daily_snapshots": self.daily_snapshots,
            "skipped": self.skipped,
        }
        PORT_FILE.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")

    # ── Buy logic ───────────────────────────────────────────────────────────
    def try_buy(
        self,
        asin:        str,
        title:       str,
        category:    str,
        source_cost: float,
        sell_price:  float,
        fees:        float,
        max_cogs:    float,
        is_estimate: bool = False,
        reason_skip: str  = "",
    ) -> Optional[Position]:
        """Evaluate a candidate and add a position if it passes all gates."""
        payout = sell_price - fees
        profit = payout - source_cost
        roi    = profit / source_cost if source_cost > 0 else 0

        # Hard gates
        if source_cost <= 0:
            self._skip(asin, title, f"no source cost")
            return None
        if source_cost > max_cogs:
            self._skip(asin, title, f"source ${source_cost:.2f} > max_cogs ${max_cogs:.2f}")
            return None
        if roi < float(MIN_ROI):
            self._skip(asin, title, f"ROI {roi:.0%} < 30% min")
            return None

        budget = Decimal(str(self.budget_remaining))
        if budget < Decimal("30"):
            self._skip(asin, title, "budget exhausted")
            return None

        # Already have this ASIN open?
        if any(p.asin == asin and p.status == "open" for p in self.positions):
            self._skip(asin, title, "already in portfolio")
            return None

        # Size position: min(suggested_qty, 20% of budget / source_cost, budget / source_cost)
        max_alloc = budget * MAX_POSITION_PCT
        qty = max(1, int(float(max_alloc) // source_cost))
        total = Decimal(str(source_cost * qty)).quantize(CENT, ROUND_HALF_UP)

        # Don't exceed remaining budget
        while total > budget and qty > 1:
            qty -= 1
            total = Decimal(str(source_cost * qty)).quantize(CENT, ROUND_HALF_UP)

        if total > budget:
            self._skip(asin, title, f"total cost ${total} > budget ${budget}")
            return None

        pos = Position(
            asin=asin, title=title[:60], category=category,
            buy_date=date.today().isoformat(),
            source="estimated" if is_estimate else "walmart",
            source_cost=source_cost, sell_price=sell_price,
            qty=qty, fees=fees, payout=payout, roi_pct=roi * 100,
            max_cogs=max_cogs,
        )
        self.positions.append(pos)
        self.budget_remaining = float(budget - total)
        log.info("BUY %s x%d @ $%.2f  ROI=%.0f%%  budget_left=$%.2f",
                 asin, qty, source_cost, roi * 100, self.budget_remaining)
        return pos

    def _skip(self, asin: str, title: str, reason: str) -> None:
        self.skipped.append({"asin": asin, "title": title[:50], "reason": reason,
                             "date": date.today().isoformat()})

    # ── Daily update ────────────────────────────────────────────────────────
    def daily_mark_to_market(self, price_updates: dict[str, float]) -> dict:
        """Update open positions with current BB prices and compute P&L."""
        total_unrealized = Decimal("0")
        total_invested   = Decimal("0")

        for pos in self.positions:
            if pos.status != "open":
                continue

            # Check if position has expired (> 30 days old) → force close at current price
            buy_dt  = date.fromisoformat(pos.buy_date)
            age     = (date.today() - buy_dt).days
            cur_bb  = price_updates.get(pos.asin, pos.sell_price)   # keep original if no update
            cur_payout = cur_bb - pos.fees

            if age >= SELL_DAYS:
                # Expire: assume full sell-through at current BB
                realized = (cur_payout - pos.source_cost) * pos.qty
                pos.status      = "closed"
                pos.close_date  = date.today().isoformat()
                pos.close_price = cur_bb
                pos.realized_pnl = round(realized, 2)
                pos.notes = f"expired day {age}"
                log.info("CLOSE %s day=%d realized=$%.2f", pos.asin, age, realized)
            else:
                unreal = Decimal(str((cur_payout - pos.source_cost) * pos.qty))
                total_unrealized += unreal
                total_invested   += Decimal(str(pos.source_cost * pos.qty))
                pos.notes = f"day {age} | cur_bb=${cur_bb:.2f}"

        realized_sum = sum(
            (p.realized_pnl or 0) for p in self.positions if p.status == "closed"
        )

        snapshot = {
            "date":          date.today().isoformat(),
            "budget_remaining": round(self.budget_remaining, 2),
            "open_positions": len([p for p in self.positions if p.status == "open"]),
            "unrealized_pnl": float(total_unrealized.quantize(CENT, ROUND_HALF_UP)),
            "realized_pnl":  round(realized_sum, 2),
            "total_pnl":     round(float(total_unrealized) + realized_sum, 2),
            "invested":      float(total_invested.quantize(CENT, ROUND_HALF_UP)),
        }
        self.daily_snapshots.append(snapshot)
        return snapshot

    # ── Report ──────────────────────────────────────────────────────────────
    def summary(self) -> str:
        lines = [
            f"=== Paper Trading Portfolio ===",
            f"Start: {self.start_date}  |  Budget: ${self.budget_start:.2f}  |  Remaining: ${self.budget_remaining:.2f}",
            f"Positions: {len(self.positions)} total  ({len([p for p in self.positions if p.status=='open'])} open)",
            "",
        ]
        for p in sorted(self.positions, key=lambda x: x.buy_date, reverse=True):
            buy_dt = date.fromisoformat(p.buy_date)
            age    = (date.today() - buy_dt).days
            cur_pnl = p.realized_pnl if p.status == "closed" else \
                      round((p.payout - p.source_cost) * p.qty, 2)
            tag = "[CLOSED]" if p.status == "closed" else f"[day {age}]"
            title = p.title[:40].encode("ascii","replace").decode()
            lines.append(
                f"  {tag} {p.asin}  x{p.qty} @ ${p.source_cost:.2f} -> ${p.sell_price:.2f}  "
                f"ROI={p.roi_pct:.0f}%  P&L=${cur_pnl:.2f}  {title}"
            )
        if self.daily_snapshots:
            last = self.daily_snapshots[-1]
            lines += [
                "",
                f"Today P&L - Unrealized: ${last['unrealized_pnl']:.2f}  "
                f"Realized: ${last['realized_pnl']:.2f}  "
                f"Total: ${last['total_pnl']:.2f}",
            ]
        return "\n".join(lines)
