"""Upload a Tactical Arbitrage CSV export and confirm the leads."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import contextlib
import io

import streamlit as st

st.set_page_config(page_title="TA Import | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 📥 Tactical Arbitrage Import")
st.caption("In TA: View Results → Download All → CSV, then upload it here. Each lead is checked against "
           "your account (eligibility), Keepa rules, Amazon's live Buy Box and exact fees. Confirmed buys "
           "appear on the Candidates page.")

f = st.file_uploader("TA results CSV", type=["csv"])
if f and st.button("Check these leads", type="primary"):
    from scripts.import_ta import run
    buf = io.StringIO()
    with st.spinner("Checking leads (eligibility, Keepa, Amazon fees)… this can take a few minutes"):
        with contextlib.redirect_stdout(buf):
            confirmed = run(f.getvalue().decode("utf-8-sig", errors="replace"))
    st.success(f"{len(confirmed)} confirmed buys — see the Candidates page." if confirmed
               else "No confirmed buys in this file.")
    st.code(buf.getvalue()[-6000:] or "(no output)")
