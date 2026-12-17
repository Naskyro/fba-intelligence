"""Data Explorer page — browse collected products and history."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import streamlit as st

st.set_page_config(page_title="Data Explorer | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 🔎 Data Explorer")
st.caption("Browse products and historical observations collected from Keepa.")

st.info(
    "Data Explorer requires a connected PostgreSQL database and at least one completed "
    "ingestion run. Configure the database and run the worker to populate data."
)

try:
    from app.database.session import get_session
    import sqlalchemy as sa
    with get_session() as session:
        result = session.execute(sa.text("SELECT COUNT(*) FROM product")).scalar()
        st.metric("Products in database", result)
except Exception as exc:
    st.warning(f"Database not available: {exc}")
    st.stop()


