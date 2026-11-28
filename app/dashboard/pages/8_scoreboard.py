"""Paper Trading — Scoreboard dashboard page."""
from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Scoreboard | FBA Intelligence", layout="wide")
st.title("Paper Trading — Scoreboard")
st.caption("Graduation targets: price hold ≥80%, sell-through ≥70%, profit≥$0 for 85%, competition creep ≤20%.")

from app.core.pipeline.grade import Scoreboard, OutcomeRecord, compute_scoreboard
from decimal import Decimal

st.info("No live outcomes yet — scoreboard populates after grading runs. "
        "Backtest runs in Week 1 against 300+ ASINs from Keepa history.")

# ── Demo scoreboard using placeholder data ─────────────────────────────────
demo_outcomes = [
    OutcomeRecord(1, 30, Decimal("23.50"), Decimal("22.00"), 110, 3, Decimal("0.10"),
                  Decimal("15.40"), Decimal("5.20"), True, True, True, False),
    OutcomeRecord(2, 30, Decimal("22.00"), Decimal("21.00"), 90, 4, Decimal("0.12"),
                  Decimal("11.80"), Decimal("3.10"), True, True, True, False),
    OutcomeRecord(3, 30, Decimal("20.00"), Decimal("17.00"), 50, 5, Decimal("0.08"),
                  Decimal("8.40"), Decimal("-1.20"), False, False, False, True),
    OutcomeRecord(4, 30, Decimal("28.00"), Decimal("26.00"), 180, 2, Decimal("0.05"),
                  Decimal("25.20"), Decimal("8.50"), True, True, True, False),
    OutcomeRecord(5, 30, Decimal("19.00"), Decimal("16.00"), 70, 6, Decimal("0.15"),
                  Decimal("9.80"), Decimal("1.80"), False, True, True, False),
]

board = compute_scoreboard(demo_outcomes)

st.subheader("Demo Scoreboard (5 graded outcomes — illustrative)")

TARGET_PASS = "🟢"
TARGET_FAIL = "🔴"
NA = "⚪"

def _pass_icon(val, target, invert=False):
    if val is None:
        return NA
    return (TARGET_PASS if val >= target else TARGET_FAIL) if not invert else \
           (TARGET_PASS if val <= target else TARGET_FAIL)

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric(
    f"{_pass_icon(board.price_hold_pct, 0.80)} Price Hold",
    f"{board.price_hold_pct:.1%}" if board.price_hold_pct else "n/a",
    help="Share of picks where actual buy-box low stayed ≥ P_stress. Target: ≥80%"
)
col2.metric(
    f"{_pass_icon(board.sell_through_pct, 0.70)} Sell-Through",
    f"{board.sell_through_pct:.1%}" if board.sell_through_pct else "n/a",
    help="Share of picks where implied units ≥ predicted my_30d. Target: ≥70%"
)
col3.metric(
    f"{_pass_icon(board.profit_hold_0_pct, 0.85)} Profit ≥$0",
    f"{board.profit_hold_0_pct:.1%}" if board.profit_hold_0_pct else "n/a",
    help="Share of picks with profit ≥$0 at max_cogs. Target: ≥85%"
)
col4.metric(
    f"{_pass_icon(board.profit_hold_250_pct, 0.70)} Profit ≥$2.50",
    f"{board.profit_hold_250_pct:.1%}" if board.profit_hold_250_pct else "n/a",
    help="Share of picks with profit ≥$2.50 at max_cogs. Target: ≥70%"
)
col5.metric(
    f"{_pass_icon(board.competition_creep_pct, 0.20, invert=True)} Competition Creep",
    f"{board.competition_creep_pct:.1%}" if board.competition_creep_pct is not None else "n/a",
    help="Share of picks where FBA offer count rose >50%. Target: ≤20%"
)

st.divider()
graduation = "🟢 GRADUATED — ready for $500 batch" if board.graduated else "🔴 NOT YET — continue testing"
st.subheader(f"Graduation status: {graduation}")
st.caption(f"Requires ≥50 graded predictions. Currently: {board.total_graded}")

st.divider()
st.subheader("How the 2-week test works")
col_a, col_b = st.columns(2)
with col_a:
    st.markdown("""
**Week 1 — Backtest**
- Score ≥300 ASINs "as of" 60–90 days ago using only Keepa data timestamped before that date
- Grade at 30 and 60 day horizons immediately
- Scoreboard populates in days

**Week 2 — Live picks**
- Score new ASINs daily
- Grade at 7 days and 14 days
- Compare live results with backtest
""")
with col_b:
    st.markdown("""
**After 2 weeks**
- If all scoreboard targets are met with ≥50 picks → decide on the $500 batch
- Buy 3–5 SKUs still passing that day
- Each SKU ≤35% of batch budget

**What the $500 batch proves**
- These are estimates built on Keepa numbers, not real sales
- Only the actual batch shows what your offer sells
""")
