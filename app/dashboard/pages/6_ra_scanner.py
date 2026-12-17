"""Retail Arbitrage Scanner — find, evaluate, and rank sourcing opportunities."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from decimal import Decimal

import streamlit as st

st.set_page_config(page_title="RA Scanner | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## RA Scanner")
st.caption(
    "Enter ASINs you found at a retailer. The tool checks the buy-box price, "
    "calculates your ROI, verifies gating status, and ranks by opportunity."
)

from app.config.settings import get_settings
from app.core.arbitrage.deal import compute_deal
from app.core.arbitrage.ranker import rank_deals
from app.providers.amazon_sp.eligibility import EligibilityStatus, check_eligibility
from app.providers.seller_amp.links import build_sas_url

settings = get_settings()

# ── Sidebar inputs ─────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Your Costs")
    source_cost = st.number_input("Source cost per unit ($)", min_value=0.01, value=10.00, step=0.01,
                                  help="What you pay at Walmart / Target / etc.")
    inbound = st.number_input("Inbound shipping per unit ($)", min_value=0.0, value=0.30, step=0.01)
    storage = st.number_input("Monthly storage per unit ($)", min_value=0.0, value=0.25, step=0.01)
    return_rate = st.number_input("Return rate %", min_value=0.0, max_value=50.0, value=5.0, step=0.5)

    st.header("Thresholds")
    min_roi = st.number_input("Minimum ROI %", min_value=0.0, value=float(settings.ra_min_roi_pct), step=1.0)
    available_capital = st.number_input("Available capital ($)", min_value=0.0, value=1000.0, step=100.0)

    st.header("Source")
    retailer = st.text_input("Retailer", value="walmart.com")

# ── ASIN entry ─────────────────────────────────────────────────────────────────
st.subheader("Step 1 — Enter ASINs to evaluate")
asin_input = st.text_area(
    "ASINs (one per line or comma-separated)",
    placeholder="B08N5WRWNW\nB07XJ8C8F5",
    height=120,
)

col_ref, col_fba, col_ref_pct = st.columns(3)
with col_ref_pct:
    referral_pct = st.number_input("Referral fee %", min_value=0.0, max_value=50.0, value=15.0, step=0.1)
with col_fba:
    fba_fee_input = st.number_input("FBA fulfillment fee ($)", min_value=0.0, value=4.00, step=0.01,
                                    help="From Amazon Revenue Calculator or Keepa fbaFees field.")
with col_ref:
    manual_sell_price = st.number_input(
        "Override sell price ($, 0 = use buy-box data)",
        min_value=0.0, value=0.0, step=0.01,
    )

evaluate = st.button("Evaluate deals", type="primary")

if evaluate and asin_input.strip():
    raw = asin_input.replace(",", "\n").splitlines()
    asins = [a.strip().upper() for a in raw if a.strip()]

    st.divider()
    st.subheader(f"Step 2 — Gating check ({len(asins)} ASINs)")

    if not settings.sp_api_configured:
        st.warning(
            "SP-API credentials not configured — gating status shows as UNKNOWN. "
            "Set SP_API_* variables in .env after your Amazon account is verified."
        )

    deals = []
    with st.spinner("Checking eligibility and calculating deals..."):
        for asin in asins:
            elig = check_eligibility(asin)
            is_gated = elig.status == EligibilityStatus.NOT_ELIGIBLE

            # Determine sell price: use manual override or fallback to source_cost × 3 (placeholder)
            # In production this comes from Keepa buy-box history via analyze_buybox_history()
            if manual_sell_price > 0:
                sell_p = Decimal(str(manual_sell_price))
            else:
                # Placeholder until Keepa is live: use a 3× markup as an illustrative example
                sell_p = (Decimal(str(source_cost)) * Decimal("3")).quantize(Decimal("0.01"))
                st.info(
                    f"No live buy-box data yet for {asin}. "
                    f"Using illustrative 3× markup (${float(sell_p):.2f}). "
                    "Connect Keepa to get real buy-box prices."
                )

            deal = compute_deal(
                asin=asin,
                source_cost=Decimal(str(source_cost)),
                sell_price=sell_p,
                referral_fee_rate=Decimal(str(referral_pct / 100)),
                fba_fee=Decimal(str(fba_fee_input)),
                inbound_per_unit=Decimal(str(inbound)),
                storage_per_unit=Decimal(str(storage)),
                return_rate=Decimal(str(return_rate / 100)),
                is_gated=is_gated,
                marketplace="amazon.com",
                source=retailer,
                min_roi_pct=Decimal(str(min_roi)),
            )

            # Attach Seller Amp URL
            sas_url = build_sas_url(
                asin=asin,
                source_cost=Decimal(str(source_cost)),
                sell_price=sell_p,
                integration_token=settings.seller_amp_integration_token or None,
            )
            from dataclasses import replace
            deal = replace(deal, seller_amp_url=sas_url)
            deals.append(deal)

    # Rank
    ranked = rank_deals(deals, available_capital=Decimal(str(available_capital)))

    st.subheader("Step 3 — Ranked opportunities")

    _GATE_ICON = {
        "PASS": "✅",
        "WARN": "⚠️",
        "REJECT": "❌",
        "GATED": "🔒",
        "AMAZON_ON_LISTING": "🚫",
        "INSUFFICIENT_DATA": "❓",
    }

    for rd in ranked:
        d = rd.deal
        icon = _GATE_ICON.get(d.gate.value, "?")
        rank_label = f"#{rd.rank}" if rd.rank > 0 else "REJECTED"
        with st.expander(f"{icon} {rank_label} — {d.asin}  |  ROI: {d.roi_pct:.1f}%  |  Contribution: ${d.contribution:.2f}", expanded=(rd.rank == 1)):
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Source cost", f"${d.source_cost:.2f}")
            col2.metric("Sell price", f"${d.recommended_sell_price:.2f}")
            col3.metric("Contribution", f"${d.contribution:.2f}")
            col4.metric("ROI", f"{d.roi_pct:.1f}%")

            col5, col6, col7, col8 = st.columns(4)
            col5.metric("Break-even source cost", f"${d.break_even_source_cost:.2f}")
            col6.metric("FBA sellers", str(d.seller_count_fba) if d.seller_count_fba is not None else "?")
            col7.metric("Monthly sold", str(d.monthly_sold_estimate) if d.monthly_sold_estimate else "?")
            col8.metric("Order qty", str(rd.recommended_order_qty))

            if rd.estimated_monthly_profit:
                st.metric("Est. monthly profit (your share)", f"${rd.estimated_monthly_profit:.2f}")

            if d.gate_reasons:
                for reason in d.gate_reasons:
                    st.write(f"{'⚠️' if d.gate.value == 'WARN' else '❌'} {reason}")

            if d.seller_amp_url:
                st.markdown(f"[Open in Seller Amp SAS]({d.seller_amp_url})")
            if rd.order_rationale:
                st.caption(f"Order logic: {rd.order_rationale}")

    if not ranked:
        st.info("No results. Enter at least one ASIN and click Evaluate.")

elif evaluate:
    st.warning("Enter at least one ASIN.")


