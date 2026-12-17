"""Watchlist & Research page — candidates, notes, and research checklist."""
from __future__ import annotations

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import streamlit as st

st.set_page_config(page_title="Watchlist & Research | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 📋 Watchlist & Research")
st.caption("Track product candidates through your research workflow.")

st.info(
    "Watchlist requires a connected database. Add candidates manually or through "
    "the discovery ingestion pipeline once Milestone 1 is active."
)

try:
    from app.database.session import get_session
    import sqlalchemy as sa
    with get_session() as session:
        count = session.execute(sa.text("SELECT COUNT(*) FROM candidate")).scalar()
        st.metric("Active candidates", count)
        rows = session.execute(
            sa.text("SELECT asin, status, added_at, notes FROM candidate ORDER BY added_at DESC LIMIT 50")
        ).fetchall()
        if rows:
            import pandas as pd
            st.dataframe(pd.DataFrame(rows, columns=["ASIN", "Status", "Added", "Notes"]),
                         use_container_width=True)
        else:
            st.write("No candidates yet.")
except Exception as exc:
    st.warning(f"Database not available: {exc}")


