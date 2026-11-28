"""Paper Trading — Candidates dashboard page.

Loads the latest scan JSON (from scripts/live_scan.py) and shows each
candidate with a live ROI calculator — enter your source cost and see
profit, ROI, and max COGS update instantly.  One-click Seller Amp links
open the SAS web app pre-filled with the ASIN and your prices.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Candidates | FBA Intelligence", layout="wide")
st.title("RA Candidates")
st.caption("From the latest Keepa scan — ranked by headroom (max\_cogs / Buy Box price).")

from app.providers.seller_amp.links import build_sas_url

REPO      = Path(__file__).resolve().parents[3]
DIGESTS   = REPO / "digests"
CENT      = Decimal("0.01")
REFERRAL  = Decimal("0.15")   # default 15% referral


def _load_latest_scan() -> tuple[list[dict], str]:
    files = sorted(DIGESTS.glob("scan_*.json"), reverse=True)
    if not files:
        return [], ""
    with open(files[0], encoding="utf-8") as f:
        data = json.load(f)
    fname = files[0].name
    all_scored = data.get("all_scored") or []
    candidates = [r for r in all_scored if r.get("decision") in ("CANDIDATE", "BUY")]
    if not candidates:
        candidates = data.get("candidates") or []
    return candidates, fname


def _roi(source_cost: Decimal, sell_price: Decimal, fees: Decimal) -> Decimal:
    payout = sell_price - fees
    profit = payout - source_cost
    if source_cost <= 0:
        return Decimal("0")
    return (profit / source_cost * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)


def _fees_from_P(P: Decimal, weight_oz: float) -> Decimal:
    """Rough fee estimate: referral (15%) + FBA by weight tier."""
    referral = (P * REFERRAL).quantize(CENT, ROUND_HALF_UP)
    # FBA rate by weight (approximate 2026 rates)
    if weight_oz <= 4:
        fba = Decimal("3.06")
    elif weight_oz <= 8:
        fba = Decimal("3.15")
    elif weight_oz <= 12:
        fba = Decimal("3.61")
    elif weight_oz <= 16:
        fba = Decimal("4.35")
    elif weight_oz <= 20:
        fba = Decimal("5.10")
    elif weight_oz <= 48:
        fba = Decimal("6.75")
    else:
        fba = Decimal("9.73")
    return referral + fba


# ── Load data ──────────────────────────────────────────────────────────────
candidates, scan_file = _load_latest_scan()

if not candidates:
    st.warning(
        "No scan data found.  Run the scanner first:\n\n"
        "```\npython scripts/live_scan.py --budget 400\n```"
    )
    st.stop()

# Sort: headroom desc, my_30d desc
def _sort(r):
    mc = float(r.get("max_cogs") or 0)
    p  = float(r.get("P") or 1)
    m  = float(r.get("my_30d") or 0)
    return (-(mc / p if p > 0 else 0), -m)

candidates.sort(key=_sort)

tokens_used = 0
try:
    path = sorted(DIGESTS.glob("scan_*.json"), reverse=True)[0]
    with open(path, encoding="utf-8") as f:
        tokens_used = json.load(f).get("tokens_used", 0)
except Exception:
    pass

col1, col2, col3 = st.columns(3)
col1.metric("Candidates", len(candidates))
col2.metric("Scan file", scan_file)
col3.metric("Keepa tokens used", tokens_used)

st.caption(
    "**Eligibility:** To see gating status in Seller Amp, install the "
    "[SAS Chrome extension](https://selleramp.com) and connect your Seller Central "
    "account under SAS → Settings → Seller Central.  Then every link below shows "
    "a green/red eligibility indicator automatically."
)

st.divider()

# ── Global source-cost override ────────────────────────────────────────────
with st.sidebar:
    st.header("Source Cost Override")
    st.caption("Set a default cost here — overridden per-item below.")
    global_cost = st.number_input(
        "Default source cost ($)", min_value=0.0, value=0.0, step=0.50, format="%.2f"
    )
    st.divider()
    st.markdown("**How to use:**")
    st.markdown("1. Run `scripts/live_scan.py` to refresh candidates")
    st.markdown("2. Set your source cost (what you found it for at Walmart/Target)")
    st.markdown("3. Click **Open in Seller Amp** to verify eligibility + fees")
    st.markdown("4. If green (eligible), source the product")
    st.divider()
    st.markdown("**Integration token (optional)**")
    st.caption("Email support@selleramp.com to get a tp_integration_token for deeper integration.")

st.subheader("Candidates — enter your source cost per item")

# ── Per-candidate rows ─────────────────────────────────────────────────────
for rank, r in enumerate(candidates, 1):
    asin    = r.get("asin", "")
    P_raw   = r.get("P")
    mc_raw  = r.get("max_cogs")
    m30_raw = r.get("my_30d")
    P       = Decimal(str(P_raw))  if P_raw  else Decimal("0")
    mc      = Decimal(str(mc_raw)) if mc_raw else Decimal("0")
    m30     = float(m30_raw) if m30_raw else 0.0
    weight  = float(r.get("weight_oz") or 16.0)
    fees    = _fees_from_P(P, weight) if P > 0 else Decimal("0")
    payout  = (P - fees).quantize(CENT, ROUND_HALF_UP) if P > 0 else Decimal("0")

    headroom = f"{float(mc)/float(P):.0%}" if mc and P else "n/a"
    amz_flag = " ⚑ Amazon on listing" if r.get("amazon_on_listing") else ""
    title    = (r.get("title") or asin).encode("ascii", "replace").decode("ascii")[:55]
    decision = r.get("decision", "?")
    icon     = {"CANDIDATE": "🟡", "BUY": "🟢"}.get(decision, "🔴")

    label = f"{icon} #{rank}  {asin}  |  BB=${float(P):.2f}  max\_cogs=${float(mc):.2f}  headroom={headroom}{amz_flag}"

    with st.expander(label, expanded=(rank <= 3)):
        st.markdown(f"**{title}**")
        st.caption(f"Category: {r.get('category')}  |  {weight:.1f} oz  |  "
                   f"{r.get('count_new', '?')} new FBA offers  |  "
                   f"monthly_sold: {r.get('monthly_sold', 'n/a')}")

        # Row 1: Keepa-derived metrics
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Buy Box (P)", f"${float(P):.2f}")
        c2.metric("max_cogs", f"${float(mc):.2f}", help="Max you can pay and still hit 30% ROI")
        c3.metric("my_30d (units)", f"{m30:.0f}")
        c4.metric("Suggested qty", str(r.get("suggested_qty") or "?"))

        st.divider()

        # Row 2: Source cost input + live ROI
        cost_key = f"cost_{asin}"
        default_cost = global_cost if global_cost > 0 else 0.0
        source_cost_val = st.number_input(
            f"Your source cost for {asin} ($)",
            min_value=0.0,
            value=default_cost,
            step=0.25,
            format="%.2f",
            key=cost_key,
            help="What you can buy it for at Walmart, Target, etc.",
        )

        if source_cost_val > 0:
            sc  = Decimal(str(source_cost_val)).quantize(CENT, ROUND_HALF_UP)
            roi = _roi(sc, P, fees)
            profit_per_unit = (payout - sc).quantize(CENT, ROUND_HALF_UP)
            profit_30d      = float(profit_per_unit) * m30 if m30 > 0 else 0.0
            margin_pct      = (profit_per_unit / P * 100).quantize(Decimal("0.1")) if P > 0 else Decimal("0")

            viable = roi >= Decimal("30") and sc <= mc
            status = "✅ VIABLE — above 30% ROI threshold" if viable else "❌ Below 30% ROI — find it cheaper or skip"

            r1, r2, r3, r4 = st.columns(4)
            r1.metric("ROI", f"{roi}%", delta=f"{float(roi)-30:.1f}% vs 30% min",
                      delta_color="normal" if viable else "inverse")
            r2.metric("Profit/unit", f"${float(profit_per_unit):.2f}")
            r3.metric("Est. 30d profit", f"${profit_30d:.0f}")
            r4.metric("Margin", f"{margin_pct}%")

            st.info(status)

            if sc > mc:
                st.warning(
                    f"Source cost (${float(sc):.2f}) exceeds max_cogs (${float(mc):.2f}).  "
                    f"You need to find it for at least ${float(mc):.2f} or less."
                )

            # Build SAS URL with source cost pre-filled
            sas_url = build_sas_url(asin, source_cost=sc, sell_price=P)
        else:
            sas_url = build_sas_url(asin, sell_price=P)
            st.caption(
                f"Estimated fees: ${float(fees):.2f}  |  "
                f"Payout at BB price: ${float(payout):.2f}  |  "
                f"Max you can pay: **${float(mc):.2f}**"
            )

        # Seller Amp button
        st.markdown(
            f'<a href="{sas_url}" target="_blank" style="'
            f'display:inline-block;padding:8px 18px;background:#FF9900;color:white;'
            f'border-radius:6px;text-decoration:none;font-weight:bold;font-size:14px;">'
            f'Open in Seller Amp SAS</a>',
            unsafe_allow_html=True,
        )
        st.caption("Opens Seller Amp pre-filled with ASIN and your prices. "
                   "Eligibility shows green/red if your Seller Central is connected in SAS settings.")

        # Amazon listing flag
        if r.get("amazon_on_listing"):
            st.warning(
                "Amazon is currently on this listing.  The scorer filtered out "
                ">30% Amazon BB share — verify in Seller Amp before sourcing."
            )

        # Filter reasons (if any)
        reasons = r.get("reasons") or []
        if reasons:
            with st.expander("Scoring notes"):
                for reason in reasons:
                    st.write(f"- {reason}")

st.divider()
st.caption(
    "Refresh candidates: `python scripts/live_scan.py --budget 400`  |  "
    "Open all in Seller Amp: `python scripts/launch_sas.py`"
)
