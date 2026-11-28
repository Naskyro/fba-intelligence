"""Paper Trading — Today's Candidates dashboard page."""
from __future__ import annotations

from decimal import Decimal
from datetime import datetime, timezone

import streamlit as st

st.set_page_config(page_title="Candidates | FBA Intelligence", layout="wide")
st.title("Paper Trading — Candidates")
st.caption("CANDIDATE and BUY decisions from today's scoring run, ranked by headroom.")

from app.core.scoring.scorer import AsinSnapshot, Scorer, ScoringConfig
from app.core.scoring.fee_card import LARGE_STANDARD
from app.providers.seller_amp.links import build_sas_url

# ── Demo mode (runs entirely offline with synthetic data) ──────────────────
st.info("No live Keepa data yet. Showing synthetic examples so you can see the layout. "
        "Connect Keepa to populate with real picks.")

DEMO_ASINS = [
    dict(asin="B08DEMO001", bb_price=Decimal("29.99"), bb_avg_90=Decimal("28.00"),
         bb_low_90=Decimal("27.00"), monthly_sold=200, amazon_bb_share_90=Decimal("0.05"),
         competitive_fba=2, fba_offers=4, fba_offers_30d_ago=4,
         ship_weight_oz=10.0, cubic_feet=0.08, category="home_kitchen"),
    dict(asin="B08DEMO002", bb_price=Decimal("24.99"), bb_avg_90=Decimal("23.50"),
         bb_low_90=Decimal("22.49"), monthly_sold=120, amazon_bb_share_90=Decimal("0.10"),
         competitive_fba=3, fba_offers=5, fba_offers_30d_ago=5,
         ship_weight_oz=12.0, cubic_feet=0.10, category="sports_outdoors"),
    dict(asin="B08DEMO003", bb_price=Decimal("19.99"), bb_avg_90=Decimal("18.50"),
         bb_low_90=Decimal("15.00"), monthly_sold=80, amazon_bb_share_90=Decimal("0.08"),
         competitive_fba=4, fba_offers=6, fba_offers_30d_ago=5,
         ship_weight_oz=8.0, cubic_feet=0.07, category="tools_home_improvement"),
    dict(asin="B08DEMO004", bb_price=Decimal("49.99"), bb_avg_90=Decimal("47.00"),
         bb_low_90=Decimal("44.00"), monthly_sold=65, amazon_bb_share_90=Decimal("0.00"),
         competitive_fba=1, fba_offers=2, fba_offers_30d_ago=2,
         ship_weight_oz=14.0, cubic_feet=0.12, category="pet_supplies"),
    # This one should be PASS (too many FBA sellers)
    dict(asin="B08DEMO005", bb_price=Decimal("22.99"), bb_avg_90=Decimal("22.00"),
         bb_low_90=Decimal("20.00"), monthly_sold=300, amazon_bb_share_90=Decimal("0.05"),
         competitive_fba=12, fba_offers=15, fba_offers_30d_ago=14,
         ship_weight_oz=6.0, cubic_feet=0.06, category="home_kitchen"),
]

cfg = ScoringConfig(version="demo-v1")
scorer = Scorer(cfg)

results = []
for d in DEMO_ASINS:
    snap = AsinSnapshot(
        asin=d["asin"],
        taken_at=datetime.now(timezone.utc),
        size_tier=LARGE_STANDARD,
        ship_weight_oz=d["ship_weight_oz"],
        cubic_feet=d["cubic_feet"],
        category=d["category"],
        brand="DemoBrand",
        bb_price=d["bb_price"],
        bb_avg_90=d["bb_avg_90"],
        bb_low_90=d["bb_low_90"],
        monthly_sold=d["monthly_sold"],
        monthly_sold_missing=False,
        fba_offers=d["fba_offers"],
        competitive_fba=d["competitive_fba"],
        fba_offers_30d_ago=d["fba_offers_30d_ago"],
        amazon_bb_share_90=d["amazon_bb_share_90"],
    )
    r = scorer.score(snap)
    sas_url = build_sas_url(r.asin, sell_price=r.P)
    results.append((r, sas_url))

# Sort by headroom desc, my_30d desc
def _sort_key(item):
    r, _ = item
    mc = float(r.max_cogs or 0)
    p = float(r.P or 1)
    m30 = float(r.my_30d or 0)
    return (-(mc / p if p > 0 else 0), -m30)

results.sort(key=_sort_key)

# ── Summary metrics ────────────────────────────────────────────────────────
candidates = [r for r, _ in results if r.decision in ("CANDIDATE", "BUY")]
passes = [r for r, _ in results if r.decision == "PASS"]

c1, c2, c3 = st.columns(3)
c1.metric("Candidates today", len(candidates))
c2.metric("Passed (filtered out)", len(passes))
c3.metric("Total evaluated", len(results))

st.divider()

# ── Candidate table ────────────────────────────────────────────────────────
_ICON = {"CANDIDATE": "🟡", "BUY": "🟢", "PASS": "🔴"}
_PASS_REASONS_LABEL = {"PASS": "Why it was filtered out"}

for r, sas_url in results:
    icon = _ICON.get(r.decision, "?")
    headroom = f"{float(r.max_cogs)/float(r.P):.0%}" if r.max_cogs and r.P else "n/a"
    label = (f"{icon} {r.asin}  |  max_cogs=${r.max_cogs:.2f}  "
             f"headroom={headroom}  my_30d={r.my_30d:.0f}  [{r.decision}]"
             if r.max_cogs and r.my_30d else
             f"{icon} {r.asin}  [{r.decision}]")
    with st.expander(label, expanded=(r.decision == "CANDIDATE")):
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Buy Box", f"${r.P:.2f}" if r.P else "n/a")
        col2.metric("P_stress", f"${r.P_stress:.2f}" if r.P_stress else "n/a")
        col3.metric("max_cogs", f"${r.max_cogs:.2f}" if r.max_cogs else "n/a")
        col4.metric("my_30d (units)", f"{r.my_30d:.0f}" if r.my_30d else "n/a")

        col5, col6, col7, col8 = st.columns(4)
        col5.metric("Suggested qty", str(r.suggested_qty) if r.suggested_qty else "?")
        col6.metric("Payout @ P", f"${r.payout_P:.2f}" if r.payout_P else "n/a")
        col7.metric("Payout @ stress", f"${r.payout_stress:.2f}" if r.payout_stress else "n/a")
        col8.metric("Fees @ P", f"${r.fees_P:.2f}" if r.fees_P else "n/a")

        if r.reasons:
            st.write("**Reasons:**")
            for reason in r.reasons:
                st.write(f"  - {reason}")

        if sas_url:
            st.markdown(f"[Open in Seller Amp SAS]({sas_url})")
