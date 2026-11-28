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

from app.dashboard.ui import apply_theme, status_badge

settings = get_settings()
apply_theme()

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
    st.markdown("# FBA Intelligence")
    st.markdown(f'<p style="color:#5a6478;margin-top:-10px;margin-bottom:20px;">Private research tool &nbsp;·&nbsp; {_env_badge()}</p>', unsafe_allow_html=True)

    # Status row
    col1, col2, col3 = st.columns(3)
    with col1:
        ok = settings.keepa_has_credentials
        st.metric("Keepa API", "Configured" if ok else "Not configured", delta="live" if settings.keepa_live_permitted else None)
    with col2:
        st.metric("Scan mode", "LIVE" if settings.keepa_live_permitted else "Offline")
    with col3:
        st.metric("Raw storage", "Disabled" if not settings.store_raw_payloads else "Enabled")

    st.markdown('<hr style="margin:20px 0">', unsafe_allow_html=True)

    # Nav cards
    st.markdown("### Navigate")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("""
<div style="background:#161b25;border:1px solid #252d3d;border-radius:12px;padding:18px 20px;margin-bottom:10px;">
<div style="font-size:1.3rem">🩺</div>
<div style="font-weight:600;color:#e8eaf0;margin:4px 0 2px;">System Health</div>
<div style="font-size:0.78rem;color:#5a6478;">Database, token budget, job history</div>
</div>
<div style="background:#161b25;border:1px solid #252d3d;border-radius:12px;padding:18px 20px;">
<div style="font-size:1.3rem">🔎</div>
<div style="font-weight:600;color:#e8eaf0;margin:4px 0 2px;">Data Explorer</div>
<div style="font-size:0.78rem;color:#5a6478;">Browse all scanned products</div>
</div>""", unsafe_allow_html=True)
    with c2:
        st.markdown("""
<div style="background:#161b25;border:1px solid #252d3d;border-radius:12px;padding:18px 20px;margin-bottom:10px;">
<div style="font-size:1.3rem">💰</div>
<div style="font-weight:600;color:#e8eaf0;margin:4px 0 2px;">Financial Calculator</div>
<div style="font-size:0.78rem;color:#5a6478;">Unit economics, fees, ROI</div>
</div>
<div style="background:#161b25;border:1px solid #252d3d;border-radius:12px;padding:18px 20px;">
<div style="font-size:1.3rem">📊</div>
<div style="font-weight:600;color:#e8eaf0;margin:4px 0 2px;">Stress Tests</div>
<div style="font-size:0.78rem;color:#5a6478;">Scenarios A–E, cash-flow simulation</div>
</div>""", unsafe_allow_html=True)
    with c3:
        st.markdown("""
<div style="background:#1a1500;border:1px solid #FF990044;border-radius:12px;padding:18px 20px;margin-bottom:10px;">
<div style="font-size:1.3rem">🏆</div>
<div style="font-weight:600;color:#FF9900;margin:4px 0 2px;">RA Candidates</div>
<div style="font-size:0.78rem;color:#7a6a3a;">Top-ranked deals — start here</div>
</div>
<div style="background:#161b25;border:1px solid #252d3d;border-radius:12px;padding:18px 20px;">
<div style="font-size:1.3rem">📈</div>
<div style="font-weight:600;color:#e8eaf0;margin:4px 0 2px;">Scoreboard</div>
<div style="font-size:0.78rem;color:#5a6478;">Paper trade P&L tracker</div>
</div>""", unsafe_allow_html=True)

    if not settings.keepa_has_credentials:
        st.info("Set KEEPA_API_KEY in Railway Variables to enable live scanning.")


if __name__ == "__main__":
    main()
