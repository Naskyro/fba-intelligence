"""Financial Stress Tests page — Scenarios A–E and cash-flow simulation."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from decimal import Decimal

import streamlit as st

st.set_page_config(page_title="Financial Stress Tests | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 📊 Financial Stress Tests")
st.caption(
    "Scenarios A–E are pure transformations of the base assumptions. "
    "Results are hypothetical and do not predict actual outcomes."
)

st.info(
    "⚠️ Scenario D (zero-sales) and E (zero liquidation) are deliberate stress tests. "
    "A positive base-case contribution does not guarantee a profitable launch."
)

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.scenarios import ScenarioID, evaluate_all_scenarios
from app.core.finance.cashflow import SimulationParams, run_simulation

with st.sidebar:
    st.header("Base Assumptions")
    selling_price = st.number_input("Selling price ($)", min_value=0.01, value=29.99, step=0.01)
    landed_cost = st.number_input("Landed cost ($)", min_value=0.0, value=7.00, step=0.01)
    fba_fee = st.number_input("FBA fulfillment fee ($)", min_value=0.0, value=4.00, step=0.01)
    referral_pct = st.number_input("Referral fee %", min_value=0.0, max_value=50.0, value=15.0, step=0.1)
    return_rate = st.number_input("Return rate %", min_value=0.0, max_value=100.0, value=5.0, step=0.1)
    tacos = st.number_input("TACoS %", min_value=0.0, max_value=100.0, value=12.0, step=0.1)
    st.header("Cash-Flow Simulation")
    weekly_units = st.number_input("Weekly units sold", min_value=0.0, value=30.0, step=1.0)
    initial_cash = st.number_input("Starting cash ($)", min_value=0.0, value=5000.0, step=100.0)
    initial_order = st.number_input("Initial order units", min_value=0.0, value=200.0, step=10.0)

base = AssumptionSet(
    label="stress_test_base",
    selling_price=Decimal(str(selling_price)),
    referral_fee_rate=Decimal(str(referral_pct / 100)),
    fba_fulfillment_fee=Decimal(str(fba_fee)),
    storage_fee_per_unit=Decimal("0.25"),
    inbound_shipping_per_unit=Decimal("0.25"),
    return_rate=Decimal(str(return_rate / 100)),
    return_refund_fraction=Decimal("1.0"),
    return_processing_fee=Decimal("1.00"),
    landed_cost=Decimal(str(landed_cost)),
    advertising_mode=AdvertisingMode.DIRECT_TACOS,
    tacos_rate=Decimal(str(tacos / 100)),
)

suite = evaluate_all_scenarios(base)

st.subheader("Scenario Summary")
rows = []
for s in suite.scenarios:
    econ = s.economics
    rows.append({
        "Scenario": s.label,
        "Price": f"${econ.selling_price:.2f}",
        "Contribution": f"${econ.contribution:.2f}",
        "Margin": f"{econ.contribution_margin:.1%}" if econ.contribution_margin else "N/A",
        "Gate": s.gate_report.overall_state.value,
    })

import pandas as pd
st.dataframe(pd.DataFrame(rows), use_container_width=True)

st.divider()
st.subheader("Cash-Flow Simulation (Base Case)")

params = SimulationParams(
    weeks=52,
    initial_cash=Decimal(str(initial_cash)),
    initial_order_units=Decimal(str(initial_order)),
    weekly_units=Decimal(str(weekly_units)),
    sell_through_rate=Decimal("1.0"),
)

sim = run_simulation(base, params)

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total units sold", f"{sim.total_units_sold:.0f}")
col2.metric("Total contribution", f"${sim.total_contribution:.2f}")
col3.metric("Ending cash", f"${sim.ending_cash:.2f}")
col4.metric("Cash shortfall week", sim.cash_shortfall_week or "None")

if sim.warnings:
    st.warning("Simulation warnings:\n" + "\n".join(f"- {w}" for w in sim.warnings))

# Weekly cash chart
cash_data = {f"Week {s.week}": float(s.cash) for s in sim.weeks}
st.line_chart(cash_data)


