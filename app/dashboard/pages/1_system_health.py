"""System Health page — ingestion status, token accounting, job history."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import streamlit as st

st.set_page_config(page_title="System Health | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 🩺 System Health")


def _db_status() -> str:
    try:
        from app.database.session import get_session
        with get_session() as session:
            session.execute(__import__("sqlalchemy").text("SELECT 1"))
        return "✅ Connected"
    except Exception as exc:
        return f"❌ {exc}"


col1, col2 = st.columns(2)
with col1:
    st.subheader("Database")
    with st.spinner("Checking..."):
        st.write(_db_status())

with col2:
    st.subheader("Configuration")
    from app.config.settings import get_settings
    s = get_settings()
    st.write({
        "marketplace": s.default_marketplace,
        "currency": s.default_currency,
        "keepa_credentials": "configured" if s.keepa_has_credentials else "not configured",
        "live_mode": s.keepa_live_permitted,
        "raw_payload_storage": s.store_raw_payloads,
        "token_budget": s.keepa_token_budget,
    })

st.divider()
st.subheader("Token Accounting")
st.info(
    "Token accounting is per-session. After live API calls are made, "
    "the BudgetLedger summary will appear here."
)

st.divider()
st.subheader("Scheduler Jobs")
st.info(
    "Job execution history will appear here once the APScheduler worker is running "
    "and has written job_execution records to the database."
)
