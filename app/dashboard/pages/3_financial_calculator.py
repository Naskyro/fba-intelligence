"""Financial Calculator page — unit economics with configurable assumptions."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from decimal import Decimal

import streamlit as st

st.set_page_config(page_title="Financial Calculator | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 💰 Financial Calculator")
st.caption("All calculations use Decimal arithmetic. Results are based on the assumptions you configure below.")

st.info(
    "⚠️ These calculations are hypothetical estimates based on the inputs you provide. "
    "They are not predictions of actual sales, revenue, or profitability. "
    "Validate all fee inputs against Amazon Revenue Calculator before making purchasing decisions."
)

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
from app.core.finance.gates import evaluate_gates
from app.core.finance.unit_economics import compute_unit_economics

with st.sidebar:
    st.header("Pricing")
    selling_price = st.number_input("Selling price ($)", min_value=0.01, value=29.99, step=0.01)
    referral_fee_pct = st.number_input("Referral fee %", min_value=0.0, max_value=50.0, value=15.0, step=0.1)

    st.header("Fulfillment Fees")
    fba_fee = st.number_input("FBA fulfillment fee ($)", min_value=0.0, value=4.00, step=0.01)
    storage_fee = st.number_input("Monthly storage fee per unit ($)", min_value=0.0, value=0.25, step=0.01)
    inbound = st.number_input("Inbound shipping per unit ($)", min_value=0.0, value=0.25, step=0.01)

    st.header("Landed Cost")
    landed_cost = st.number_input("Landed cost per unit ($)", min_value=0.0, value=7.00, step=0.01)

    st.header("Returns")
    return_rate = st.number_input("Return rate %", min_value=0.0, max_value=100.0, value=5.0, step=0.1)
    return_fee = st.number_input("Return processing fee ($)", min_value=0.0, value=1.00, step=0.01)

    st.header("Advertising")
    ad_mode = st.selectbox("Advertising mode", ["Direct TACoS", "Derived (CPC/CVR)"])
    if ad_mode == "Direct TACoS":
        tacos = st.number_input("TACoS %", min_value=0.0, max_value=100.0, value=12.0, step=0.1)
        cpc, cvr, ad_share = 0.0, 0.0, 0.0
    else:
        tacos = 0.0
        cpc = st.number_input("CPC ($)", min_value=0.0, value=0.80, step=0.01)
        cvr = st.number_input("Conversion rate %", min_value=0.0, max_value=100.0, value=12.0, step=0.1)
        ad_share = st.number_input("Advertising attributed sales share %", min_value=0.0, max_value=100.0, value=80.0, step=1.0)

assumptions = AssumptionSet(
    label="dashboard_calculator",
    selling_price=Decimal(str(selling_price)),
    referral_fee_rate=Decimal(str(referral_fee_pct / 100)),
    fba_fulfillment_fee=Decimal(str(fba_fee)),
    storage_fee_per_unit=Decimal(str(storage_fee)),
    inbound_shipping_per_unit=Decimal(str(inbound)),
    landed_cost=Decimal(str(landed_cost)),
    return_rate=Decimal(str(return_rate / 100)),
    return_processing_fee=Decimal(str(return_fee)),
    advertising_mode=AdvertisingMode.DIRECT_TACOS if ad_mode == "Direct TACoS" else AdvertisingMode.DERIVED,
    tacos_rate=Decimal(str(tacos / 100)),
    cpc=Decimal(str(cpc)),
    conversion_rate=Decimal(str(cvr / 100)),
    advertising_attributed_sales_share=Decimal(str(ad_share / 100)),
)

result = compute_unit_economics(assumptions)
gate_report = evaluate_gates(result, assumptions)

# Results display
col1, col2, col3, col4 = st.columns(4)
col1.metric("Contribution", f"${result.contribution:.2f}")
col2.metric("Contribution margin",
            f"{result.contribution_margin:.1%}" if result.contribution_margin else "N/A")
col3.metric("Pre-ad contribution", f"${result.pre_ad_contribution:.2f}")
col4.metric("Gate status", gate_report.overall_state.value)

st.divider()
st.subheader("Fee Breakdown")
fee_data = {
    "Referral fee": float(result.fees.referral_fee),
    "FBA fulfillment fee": float(result.fees.fba_fulfillment_fee),
    "Storage fee": float(result.fees.storage_fee),
    "Inbound shipping": float(result.fees.inbound_shipping),
    "Return loss": float(result.fees.return_loss),
    "Advertising spend": float(result.advertising.spend_per_unit),
    "Landed cost": float(result.landed_cost),
}
st.bar_chart(fee_data)

st.divider()
st.subheader("Gate Outcomes")
for outcome in gate_report.outcomes:
    icon = {"PASS": "✅", "WARN": "⚠️", "REJECT": "❌",
            "BLOCKED_UNCONFIGURED": "🔒", "INVALID_INPUT": "🚫"}.get(outcome.state.value, "?")
    st.write(f"{icon} **{outcome.rule_id}** — {outcome.message}")

if result.break_even_landed_cost is not None:
    st.metric("Max affordable landed cost", f"${result.break_even_landed_cost:.2f}")
if result.break_even_cpc is not None:
    st.metric("Break-even CPC", f"${result.break_even_cpc:.2f}")


