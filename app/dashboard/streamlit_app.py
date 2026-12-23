"""FBA Intelligence — Streamlit dashboard entry point (grouped navigation + home tiles).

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

st.set_page_config(page_title="FBA Intelligence", page_icon="📦", layout="wide", initial_sidebar_state="expanded")

from app.dashboard.ui import LAVENDER, MINT, PEACH, ROSE, apply_theme, pill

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

PAGES = _ROOT / "app" / "dashboard" / "pages"

# (file, title, icon, one-line description) grouped by what you're trying to do
SECTIONS: dict[str, list[tuple[str, str, str, str]]] = {
    "Buy": [
        ("7_candidates.py", "Candidates", "🏆", "Confirmed buys with store, price and buy plan"),
        ("9_ta_import.py", "TA Import", "📥", "Upload a Tactical Arbitrage CSV and check every lead"),
        ("6_ra_scanner.py", "RA Scanner", "🛒", "Check a product you found in a store"),
    ],
    "Ungate": [
        ("10_ungate_queue.py", "Ungate Queue", "🔓", "Brands & categories to apply for, T-code items"),
    ],
    "Track": [
        ("8_scoreboard.py", "Scoreboard", "📈", "How past picks performed"),
        ("5_watchlist_research.py", "Watchlist", "👀", "Products you're keeping an eye on"),
    ],
    "Tools": [
        ("3_financial_calculator.py", "Profit Calculator", "🧮", "Fees, profit and ROI for any item"),
        ("4_financial_stress_tests.py", "Stress Tests", "🧪", "What if prices drop or sales slow"),
        ("2_data_explorer.py", "Data Explorer", "🔎", "Browse every scanned product"),
    ],
    "System": [
        ("1_system_health.py", "System Health", "🩺", "API keys, database, token budget"),
    ],
}

_pages: dict[str, st.Page] = {}


def _page(file: str, title: str, icon: str) -> st.Page:
    p = st.Page(str(PAGES / file), title=title, icon=icon, url_path=Path(file).stem.split("_", 1)[1])
    _pages[file] = p
    return p


def home() -> None:
    apply_theme()
    live = settings.keepa_has_credentials
    sp = getattr(settings, "sp_api_configured", False)
    st.markdown(
        f"""<div class="fba-hero">
<div style="font-size:2rem;font-weight:800;color:#2e2a36;">📦 FBA Intelligence</div>
<div style="color:#8a8197;margin:4px 0 10px;">Your private Amazon research buddy — find it, check it, ungate it, ship it.</div>
{pill("Keepa " + ("connected" if live else "not set"), MINT if live else ROSE)}
{pill("Amazon " + ("connected" if sp else "not set"), MINT if sp else ROSE)}
{pill("Production" if settings.app_env == "production" else "Development", LAVENDER)}
</div>""",
        unsafe_allow_html=True,
    )
    st.markdown("#### What do you want to do?")
    for section, items in SECTIONS.items():
        st.markdown(f"<div style='color:#a397b3;font-weight:800;font-size:.75rem;letter-spacing:.6px;"
                    f"margin:10px 0 6px;text-transform:uppercase;'>{section}</div>", unsafe_allow_html=True)
        cols = st.columns(3)
        for i, (file, title, icon, desc) in enumerate(items):
            with cols[i % 3]:
                st.page_link(_pages[file], label=title, icon=icon, use_container_width=True)
                st.markdown(f"<div class='fba-tile-desc'>{desc}</div>", unsafe_allow_html=True)
    st.markdown(
        f"<div style='margin-top:18px;color:#8a8197;font-size:.85rem;'>Tip: daily routine → "
        f"<b style='color:{PEACH}'>Ungate Queue</b> (apply) → <b style='color:{PEACH}'>TA Import</b> (check leads) → "
        f"<b style='color:{PEACH}'>Candidates</b> (buy).</div>",
        unsafe_allow_html=True,
    )


def main() -> None:
    nav = {"": [st.Page(home, title="Home", icon="🏠", default=True)]}
    for section, items in SECTIONS.items():
        nav[section] = [_page(f, t, i) for f, t, i, _ in items]
    st.navigation(nav).run()


main()
