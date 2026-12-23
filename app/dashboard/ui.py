"""Shared UI helpers — soft pastel theme. Inject once per page via apply_theme()."""
from __future__ import annotations
import streamlit as st

# Palette (use these in page HTML instead of hard-coded hex values)
INK = "#2e2a36"        # main text
MUTED = "#8a8197"      # secondary text
CARD = "#ffffff"
LINE = "#efe6f7"       # soft borders
PEACH = "#ff8a3d"      # primary accent
LAVENDER = "#8b6cff"
MINT = "#1f9d61"
BUTTER = "#c98a00"
ROSE = "#e0525b"
SKY = "#2f7fc1"

THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;700;800&display=swap');

html, body, [class*="css"], .stMarkdown, button, input, textarea, select {
    font-family: 'Nunito', sans-serif !important;
}
.stApp {
    background: radial-gradient(1200px 600px at 100% -10%, #ffe9d9 0%, rgba(255,233,217,0) 60%),
                radial-gradient(900px 500px at -10% 10%, #efe7ff 0%, rgba(239,231,255,0) 55%),
                #fffaf4;
    color: #2e2a36;
}
.block-container { padding-top: 1.6rem !important; max-width: 1180px; }

/* Sidebar */
[data-testid="stSidebar"] {
    background: #fbf7ff !important;
    border-right: 1px solid #efe6f7;
}
[data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] {
    border-radius: 12px !important;
    padding: 6px 12px !important;
    color: #4a4458 !important;
    font-weight: 600;
}
[data-testid="stSidebarNav"] a:hover, [data-testid="stSidebarNavLink"]:hover {
    background: #ffeadb !important;
    color: #ff8a3d !important;
}
[data-testid="stSidebarNavLink"][aria-current="page"] {
    background: linear-gradient(90deg, #ffe3cf, #f1e9ff) !important;
    color: #2e2a36 !important;
}
[data-testid="stNavSectionHeader"] {
    color: #a397b3 !important;
    font-weight: 800 !important;
    letter-spacing: .6px;
    text-transform: uppercase;
    font-size: .72rem !important;
}

/* Headings */
h1 { font-size: 2rem !important; font-weight: 800 !important; color: #2e2a36 !important; letter-spacing: -.4px; }
h2 { font-size: 1.45rem !important; font-weight: 800 !important; color: #2e2a36 !important; }
h3 { font-size: 1.12rem !important; font-weight: 700 !important; color: #4a4458 !important; }
h4 { color: #4a4458 !important; }

/* Metric cards */
[data-testid="stMetric"] {
    background: #ffffff;
    border: 1px solid #efe6f7;
    border-radius: 18px;
    padding: 16px 20px !important;
    box-shadow: 0 6px 18px rgba(139,108,255,.07);
}
[data-testid="stMetricLabel"] { color: #8a8197 !important; font-weight: 700 !important; font-size: .78rem !important; }
[data-testid="stMetricValue"] { color: #2e2a36 !important; font-weight: 800 !important; }

/* Expanders / cards */
[data-testid="stExpander"] {
    background: #ffffff !important;
    border: 1px solid #efe6f7 !important;
    border-radius: 18px !important;
    box-shadow: 0 4px 14px rgba(46,42,54,.05);
    margin-bottom: 10px !important;
}
[data-testid="stExpander"]:hover { border-color: #ffc9a6 !important; }
[data-testid="stExpander"] summary { font-weight: 700; }

/* Buttons */
.stButton > button, .stDownloadButton > button, .stLinkButton > a {
    border-radius: 999px !important;
    font-weight: 700 !important;
    border: 1px solid #efe6f7 !important;
    background: #ffffff !important;
    color: #4a4458 !important;
    padding: 6px 16px !important;
    transition: all .15s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stLinkButton > a:hover {
    border-color: #ff8a3d !important; color: #ff8a3d !important; transform: translateY(-1px);
}
.stButton > button[kind="primary"], .stLinkButton > a[kind="primary"],
.stButton > button[data-testid="stBaseButton-primary"], .stLinkButton > a[data-testid="stBaseLinkButton-primary"] {
    background: linear-gradient(135deg, #ff9a52, #ff7a3d) !important;
    color: #ffffff !important; border: none !important;
    box-shadow: 0 4px 12px rgba(255,122,61,.28);
}

/* Inputs */
.stTextInput input, .stNumberInput input, [data-baseweb="select"] > div, .stTextArea textarea {
    border-radius: 12px !important;
    border-color: #e6dcf2 !important;
    background: #ffffff !important;
}

/* Tables */
[data-testid="stDataFrame"] { border: 1px solid #efe6f7; border-radius: 14px; overflow: hidden; }

/* Alerts */
[data-testid="stAlert"] { border-radius: 16px !important; border: none !important; }

/* Tabs */
.stTabs [data-baseweb="tab"] { border-radius: 12px 12px 0 0; font-weight: 700; }
.stTabs [aria-selected="true"] { color: #ff8a3d !important; }

/* Misc */
hr { border-color: #efe6f7 !important; }
code { background: #f5efff !important; color: #6b4fe0 !important; border-radius: 6px; padding: 1px 6px; }
.stCaption, [data-testid="stCaptionContainer"] { color: #8a8197 !important; }
[data-testid="stProgressBar"] > div > div { background: linear-gradient(90deg, #ff9a52, #8b6cff) !important; }

/* Home tiles (st.page_link) */
[data-testid="stPageLink"] a {
    background: #ffffff;
    border: 1px solid #efe6f7;
    border-radius: 20px;
    padding: 18px 18px !important;
    box-shadow: 0 6px 18px rgba(139,108,255,.08);
    transition: all .15s ease;
    min-height: 64px;
}
[data-testid="stPageLink"] a:hover {
    border-color: #ffb88a; transform: translateY(-2px);
    box-shadow: 0 10px 22px rgba(255,138,61,.16);
}
[data-testid="stPageLink"] p { font-weight: 800 !important; font-size: 1.02rem !important; color: #2e2a36 !important; }
.fba-tile-desc { color: #8a8197; font-size: .82rem; margin: -6px 4px 14px 6px; }
.fba-hero {
    background: linear-gradient(135deg, #fff1e6 0%, #f3ecff 100%);
    border: 1px solid #efe6f7; border-radius: 24px; padding: 22px 26px; margin-bottom: 18px;
}
.fba-pill {
    display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: .76rem; font-weight: 700;
    margin-right: 6px;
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


def pill(text: str, color: str = PEACH) -> str:
    return f'<span class="fba-pill" style="background:{color}1f;color:{color};">{text}</span>'


def status_badge(label: str, ok: bool, ok_text: str = "OK", bad_text: str = "Error") -> str:
    return pill(f"{label}: {ok_text if ok else bad_text}", MINT if ok else ROSE)


def candidate_rank_badge(rank: int) -> str:
    colors = {1: "#e3a400", 2: "#9a9aa6", 3: "#b86b2a"}
    return f'<span style="color:{colors.get(rank, PEACH)};font-weight:800;font-size:1rem;">#{rank}</span>'
