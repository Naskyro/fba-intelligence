"""Paper Trading — Scoreboard & Portfolio P&L dashboard page."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import json
from datetime import date
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Scoreboard | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 📈 Paper Trading — Scoreboard")

REPO      = Path(__file__).resolve().parents[3]
PORT_FILE = REPO / "digests" / "portfolio.json"


def _load_portfolio():
    if PORT_FILE.exists():
        return json.loads(PORT_FILE.read_text(encoding="utf-8"))
    return None


port = _load_portfolio()

if port is None:
    st.warning("No portfolio yet. Run: `python scripts/init_paper_trade.py`")
    st.stop()
    port = {}   # safety fallback for non-Streamlit import contexts

# ── Summary metrics ─────────────────────────────────────────────────────────
positions   = [p for p in (port.get("positions", []) or []) if p]
snapshots   = [s for s in (port.get("daily_snapshots", []) or []) if s]
open_pos    = [p for p in positions if p.get("status") == "open"]
closed_pos  = [p for p in positions if p.get("status") == "closed"]
budget_rem  = port.get("budget_remaining", 0)
budget_start= port.get("budget_start", 1000)
start_date  = port.get("start_date", "")

days_running = (date.today() - date.fromisoformat(start_date)).days if start_date else 0

last_snap = (snapshots[-1] or {}) if snapshots else {}
unreal    = last_snap.get("unrealized_pnl", 0)
realized  = last_snap.get("realized_pnl", 0)
total_pnl = last_snap.get("total_pnl", 0)
invested  = last_snap.get("invested", budget_start - budget_rem)

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Day", days_running, help="Days since experiment started")
col2.metric("Open Positions", len(open_pos))
col3.metric("Total P&L", f"${total_pnl:.2f}",
            delta=f"{total_pnl/budget_start*100:.1f}% of $1k" if budget_start else None)
col4.metric("Unrealized", f"${unreal:.2f}")
col5.metric("Realized", f"${realized:.2f}")

st.caption(
    f"Started: {start_date}  |  Budget: ${budget_start:.0f}  |  Remaining: ${budget_rem:.2f}  |  "
    f"Deployed: ${budget_start - budget_rem:.2f}  |  "
    f"To run snapshot: `python scripts/daily_runner.py`"
)

st.divider()

# ── P&L history chart ────────────────────────────────────────────────────────
if snapshots:
    import pandas as pd
    df = pd.DataFrame(snapshots)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")

    st.subheader("Daily P&L History")
    if "total_pnl" in df.columns:
        st.line_chart(df[["total_pnl", "unrealized_pnl", "realized_pnl"]])
else:
    st.info("P&L chart appears after first daily snapshot runs. Run `python scripts/daily_runner.py` now.")

st.divider()

# ── Open positions table ─────────────────────────────────────────────────────
st.subheader(f"Open Positions ({len(open_pos)})")

if open_pos:
    rows = []
    for p in sorted(open_pos, key=lambda x: x.get("roi_pct", 0), reverse=True):
        buy_dt = date.fromisoformat(p["buy_date"])
        age    = (date.today() - buy_dt).days
        pnl_unreal = round((p["payout"] - p["source_cost"]) * p["qty"], 2)
        gated  = p.get("category","") in ("", "walmart_clearance") or \
                 "hypothetical" in p.get("notes","").lower()
        tag    = "GATED/HYPO" if p.get("source") == "estimated" else "REALISTIC"
        rows.append({
            "ASIN": p["asin"],
            "Title": p["title"][:35],
            "Tag": tag,
            "Day": age,
            "Qty": p["qty"],
            "Source $": f"${p['source_cost']:.2f}",
            "Sell $": f"${p['sell_price']:.2f}",
            "ROI %": f"{p['roi_pct']:.0f}%",
            "Unrealized P&L": f"${pnl_unreal:.2f}",
            "SAS": f"https://sas.selleramp.com/sas/lookup?asin={p['asin']}&sas_sale_price={p['sell_price']:.2f}",
        })

    import pandas as pd
    df_pos = pd.DataFrame(rows)
    # Show table without SAS column inline, then buttons below
    display_cols = [c for c in df_pos.columns if c != "SAS"]
    st.dataframe(df_pos[display_cols], use_container_width=True, hide_index=True)

    st.caption("Hypothetical/gated = DO NOT SOURCE. Tracking Amazon prices only.")
    with st.expander("Seller Amp links for all open positions"):
        for row in rows:
            st.markdown(f"[{row['ASIN']} — {row['Title']}]({row['SAS']})")
else:
    st.info("No open positions.")

# ── Closed positions ─────────────────────────────────────────────────────────
if closed_pos:
    st.divider()
    st.subheader(f"Closed Positions ({len(closed_pos)})")
    rows_c = []
    for p in sorted(closed_pos, key=lambda x: x.get("realized_pnl", 0), reverse=True):
        rows_c.append({
            "ASIN": p["asin"],
            "Title": p["title"][:35],
            "Qty": p["qty"],
            "Buy $": f"${p['source_cost']:.2f}",
            "Close $": f"${p.get('close_price', p['sell_price']):.2f}",
            "Realized P&L": f"${p.get('realized_pnl', 0):.2f}",
            "Close date": p.get("close_date", ""),
            "Notes": p.get("notes", ""),
        })
    import pandas as pd
    st.dataframe(pd.DataFrame(rows_c), use_container_width=True, hide_index=True)

st.divider()

# ── Scoreboard graduation targets ────────────────────────────────────────────
st.subheader("2-Week Experiment Goals")
st.caption("After 14 days these targets determine whether to move to real money.")

col_a, col_b, col_c = st.columns(3)
with col_a:
    st.markdown("""
**Amazon price stability**
- Do BB prices hold within 10% over 14 days?
- Does Amazon appear on any listing?
- Target: 8/10 positions hold price

**Volume estimate accuracy**
- Does my_30d match real BSR trends?
- Target: within 50% of estimate
""")
with col_b:
    st.markdown("""
**What PASS looks like (Day 14)**
- Gaming products (gated): confirm prices hold at $65-73 range
- Owala: confirm BB still $24.99-$34.99 with FBA sellers active
- Scotch tape: confirm BB still $55+ with volume
- No Amazon jumping on any listing

**What FAIL looks like**
- BB drops >15% (price competition)
- Amazon enters listing
- Monthly sold estimate was way off
""")
with col_c:
    st.markdown("""
**Decision at Day 14**
- If 7+ positions: prices held, no Amazon, volume confirmed
  → GET UNGATED, source the best 2-3 at real clearance prices
- If <5 positions pass
  → Run another scan, different categories, adjust approach

**Real sourcing targets (after experiment)**
- Gaming: apply for Electronics ungating
- Owala: check Target clearance ($14 or less for 24oz)
- Office/Tools: source from Costco Business or B2B
""")

st.divider()
st.subheader("How to Read This Experiment")
st.info(
    "These are HYPOTHETICAL source prices (80% of max_cogs). The question being answered: "
    "'If you found this item on clearance at the source price shown, would the Amazon side "
    "have worked?' After 14 days, Keepa will tell us whether Amazon prices held or crashed. "
    "That's the validation this experiment provides before spending real money."
)
