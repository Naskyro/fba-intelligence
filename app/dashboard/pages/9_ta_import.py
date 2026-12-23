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

st.divider()
st.markdown("### 🕵️ Small-seller products")
st.caption("From `python scripts/small_seller_mine.py`: products newer sellers (few ratings) carry that you're "
           "eligible for. Download the ASIN list and upload it in TA → **Reverse Search** to find store prices, "
           "then bring that TA export back here.")
_d = Path(__file__).resolve().parents[3] / "digests"
_csvs = sorted(_d.glob("ta_reverse_*.csv"))
_jsons = sorted(_d.glob("small_sellers_*.json"))
if not _csvs:
    st.info("No small-seller run yet. In the Railway console: `python scripts/small_seller_mine.py`")
else:
    import json as _json
    st.download_button(f"Download ASIN list for TA Reverse Search ({_csvs[-1].name})",
                       _csvs[-1].read_bytes(), file_name=_csvs[-1].name, mime="text/csv")
    if _jsons:
        _data = _json.loads(_jsons[-1].read_text(encoding="utf-8"))
        _rows = [{"ASIN": r["asin"], "Small sellers": r.get("small_sellers"), "Passes rules": r["decision"] in ("CANDIDATE", "BUY"),
                  "Amazon price": r.get("P"), "Max buy": r.get("max_cogs"), "Title": (r.get("title") or "")[:70],
                  "Why rejected": "; ".join(r.get("reasons") or [])[:120]}
                 for r in _data.get("eligible_checked", [])]
        _rows.sort(key=lambda x: (not x["Passes rules"], -(x["Small sellers"] or 0)))
        st.dataframe(_rows, use_container_width=True, hide_index=True)
