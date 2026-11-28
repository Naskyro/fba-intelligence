"""Shared UI helpers — inject once per page via apply_theme()."""
from __future__ import annotations
import streamlit as st


THEME_CSS = """
<style>
/* ── Google Font ── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

/* ── Global reset ── */
html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

/* ── App background ── */
.stApp {
    background: #0f1117;
    color: #e8eaf0;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background: #161b25 !important;
    border-right: 1px solid #252d3d;
}
[data-testid="stSidebar"] .stMarkdown p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] span {
    color: #9ba3b2 !important;
}
[data-testid="stSidebarNav"] a {
    color: #c8cdd8 !important;
    border-radius: 8px;
    padding: 6px 12px;
    transition: background 0.15s;
}
[data-testid="stSidebarNav"] a:hover {
    background: #252d3d !important;
    color: #FF9900 !important;
}

/* ── Main header ── */
h1 {
    font-size: 1.9rem !important;
    font-weight: 700 !important;
    color: #ffffff !important;
    letter-spacing: -0.5px;
    margin-bottom: 2px !important;
}
h2 {
    font-size: 1.3rem !important;
    font-weight: 600 !important;
    color: #d0d6e0 !important;
}
h3 {
    font-size: 1.1rem !important;
    font-weight: 600 !important;
    color: #c0c8d4 !important;
}

/* ── Metric cards ── */
[data-testid="stMetric"] {
    background: #161b25;
    border: 1px solid #252d3d;
    border-radius: 12px;
    padding: 16px 20px !important;
}
[data-testid="stMetricLabel"] {
    color: #7a8494 !important;
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}
[data-testid="stMetricValue"] {
    color: #ffffff !important;
    font-size: 1.5rem !important;
    font-weight: 700 !important;
}
[data-testid="stMetricDelta"] {
    font-size: 0.8rem !important;
}

/* ── Expander (candidate cards) ── */
[data-testid="stExpander"] {
    background: #161b25 !important;
    border: 1px solid #252d3d !important;
    border-radius: 12px !important;
    margin-bottom: 10px !important;
}
[data-testid="stExpander"]:hover {
    border-color: #FF9900 !important;
}
[data-testid="stExpanderToggleIcon"] { color: #FF9900 !important; }

/* ── Buttons ── */
.stButton > button {
    background: #FF9900 !important;
    color: #000000 !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    padding: 8px 20px !important;
    transition: opacity 0.15s;
}
.stButton > button:hover { opacity: 0.85 !important; }

/* ── Inputs & selects ── */
.stTextInput input, .stNumberInput input, .stSelectbox select,
[data-testid="stTextInput"] input {
    background: #1e2535 !important;
    border: 1px solid #2e3a50 !important;
    border-radius: 8px !important;
    color: #e8eaf0 !important;
}
.stTextInput input:focus, .stNumberInput input:focus {
    border-color: #FF9900 !important;
    box-shadow: 0 0 0 2px rgba(255,153,0,0.15) !important;
}

/* ── Tables / dataframes ── */
[data-testid="stDataFrame"] {
    border: 1px solid #252d3d;
    border-radius: 10px;
    overflow: hidden;
}

/* ── Divider ── */
hr { border-color: #252d3d !important; }

/* ── Info / warning / success boxes ── */
[data-testid="stAlert"] {
    border-radius: 10px !important;
    border: none !important;
}
.stInfo    { background: #0d2137 !important; color: #7ec8f4 !important; }
.stWarning { background: #231a06 !important; color: #f4c76a !important; }
.stSuccess { background: #072116 !important; color: #5fe0a0 !important; }
.stError   { background: #210d0d !important; color: #f47c7c !important; }

/* ── Caption / small text ── */
.stCaption, [data-testid="stCaptionContainer"] {
    color: #5a6478 !important;
    font-size: 0.78rem !important;
}

/* ── Code blocks ── */
code {
    background: #1e2535 !important;
    color: #FF9900 !important;
    border-radius: 4px;
    padding: 2px 6px;
}

/* ── Tabs ── */
.stTabs [data-baseweb="tab"] {
    color: #7a8494 !important;
    border-radius: 8px 8px 0 0;
}
.stTabs [aria-selected="true"] {
    color: #FF9900 !important;
    border-bottom: 2px solid #FF9900 !important;
}

/* ── Progress bar ── */
[data-testid="stProgressBar"] > div > div {
    background: #FF9900 !important;
}

/* ── Top page padding ── */
.block-container {
    padding-top: 1.5rem !important;
    max-width: 1200px;
}
</style>
"""


def apply_theme() -> None:
    """Call at the top of every page after set_page_config."""
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    """Render a consistent page title + optional subtitle."""
    apply_theme()
    st.markdown(f"## {title}")
    if subtitle:
        st.caption(subtitle)
    st.markdown('<hr style="margin:4px 0 18px 0">', unsafe_allow_html=True)


def status_badge(label: str, ok: bool, ok_text: str = "OK", bad_text: str = "Error") -> str:
    color = "#5fe0a0" if ok else "#f47c7c"
    text  = ok_text if ok else bad_text
    return (
        f'<span style="background:{color}22;color:{color};border:1px solid {color}44;'
        f'border-radius:6px;padding:2px 10px;font-size:0.78rem;font-weight:600;">'
        f'{label}: {text}</span>'
    )


def candidate_rank_badge(rank: int) -> str:
    colors = {1: "#FFD700", 2: "#C0C0C0", 3: "#CD7F32"}
    color = colors.get(rank, "#FF9900")
    return f'<span style="color:{color};font-weight:700;font-size:1rem;">#{rank}</span>'
