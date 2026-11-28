"""FBA Intelligence — Streamlit dashboard entry point.

Binds to 127.0.0.1 only (never publicly exposed without an authenticated
reverse proxy or VPN).  Uses synthetic/real data depending on configuration.

Run:
    streamlit run app/dashboard/streamlit_app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# Ensure repo root is on path when run directly
_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st

from app.config.settings import get_settings

st.set_page_config(
    page_title="FBA Intelligence",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

settings = get_settings()

# Auto-create all DB tables on startup (safe to run repeatedly)
try:
    from app.database.models import Base
    from sqlalchemy import create_engine
    _engine = create_engine(settings.database_url)
    Base.metadata.create_all(_engine)
    _engine.dispose()
except Exception:
    pass  # No DB configured locally — that's fine


def _env_badge() -> str:
    if settings.app_env == "production":
        return "🟢 Production"
    return "🟡 Development"


def main() -> None:
    st.title("📦 FBA Intelligence")
    st.caption(f"Private research tool — {_env_badge()}")

    st.markdown("""
    Use the sidebar pages to navigate:

    | Page | Purpose |
    |------|---------|
    | 🩺 System Health | Ingestion status, token accounting, job history |
    | 🔎 Data Explorer | Browse collected product data and history |
    | 💰 Financial Calculator | Unit economics with configurable assumptions |
    | 📊 Financial Stress Tests | Scenario A–E and cash-flow simulation |
    | 📋 Watchlist & Research | Candidates, notes, and research checklist |
    """)

    # Quick status panel
    col1, col2, col3 = st.columns(3)
    with col1:
        api_status = "✅ Configured" if settings.keepa_has_credentials else "⚠️ Not configured"
        st.metric("Keepa API", api_status)
    with col2:
        live = "🔴 LIVE" if settings.keepa_live_permitted else "⚪ Offline"
        st.metric("Live mode", live)
    with col3:
        raw_storage = "⚠️ Enabled" if settings.store_raw_payloads else "✅ Disabled (safe)"
        st.metric("Raw payload storage", raw_storage)

    if not settings.keepa_has_credentials:
        st.info(
            "Keepa API key is not configured. "
            "Set KEEPA_API_KEY in your .env file when you are ready to begin live data collection."
        )
    if settings.keepa_live_permitted:
        st.warning(
            "⚠️ Live mode is enabled. API requests will consume real tokens from your budget."
        )


if __name__ == "__main__":
    main()
