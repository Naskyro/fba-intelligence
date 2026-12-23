"""Ungate queue: brands you're allowed to apply for, ranked by how many products they'd unlock."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import time

import streamlit as st

st.set_page_config(page_title="Ungate Queue | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
from app.core.persist import load_json, save_json

BRAND_STATS = Path(__file__).resolve().parents[3] / "digests" / "brand_eligibility.json"
INVOICE_WAIT_DAYS = 60

st.markdown("## 🔓 Ungate Queue")
st.caption("Brands Amazon lets you apply for, sorted by easy-ungate likelihood (small sellers under 50 ratings carrying the brand), then by products unlocked. Click **Request "
           "approval** — if Amazon approves instantly, mark **Approved**; if it asks for invoices, mark **Needs "
           "invoice** (hidden for 60 days, then re-checked as your account grows). Never upload receipts or edited invoices.")

stats = load_json(BRAND_STATS, {})
now = time.time()


def _visible(v: dict) -> bool:
    if not v.get("approval_url") or not v.get("gated"):
        return False
    status = v.get("ungate_status")
    if status in ("approved", "denied"):
        return False
    if status == "invoice" and now - v.get("ungate_ts", 0) < INVOICE_WAIT_DAYS * 86400:
        return False
    return True


def _likelihood(v: dict) -> tuple[str, int]:
    """More small sellers on a brand = accounts like yours got in easily (often one click)."""
    n = len(v.get("small_sellers") or [])
    return ("High" if n >= 3 else "Medium" if n >= 1 else "Unknown"), n


queue = sorted(((b, v) for b, v in stats.items() if _visible(v)),
               key=lambda kv: (-_likelihood(kv[1])[1], -kv[1]["gated"]))
done = {s: sum(1 for v in stats.values() if v.get("ungate_status") == s) for s in ("approved", "invoice", "denied")}
c1, c2, c3, c4 = st.columns(4)
c1.metric("To try", len(queue))
c2.metric("Approved", done["approved"])
c3.metric("Needs invoice", done["invoice"])
c4.metric("Denied", done["denied"])

if not queue:
    st.info("Nothing to try yet. Run a scan, reverse sourcing or a TA import — gated brands get added here.")
    st.stop()


def _mark(brand: str, status: str) -> None:
    stats[brand]["ungate_status"] = status
    stats[brand]["ungate_ts"] = time.time()
    save_json(BRAND_STATS, stats)


for brand, v in queue[:50]:
    a, b, c, d, e = st.columns([3, 2, 1.2, 1.2, 1])
    lk, n = _likelihood(v)
    color = {"High": "#5fe0a0", "Medium": "#f4c76a"}.get(lk, "#7a8494")
    a.markdown(f"**{brand}**  " + chr(10) + f"<span style='color:{color}'>Easy-ungate: {lk} ({n} small sellers)</span> · "
               f"<span style='color:#7a8494'>{v['gated']} products blocked</span>", unsafe_allow_html=True)
    b.link_button("Request approval ↗", v["approval_url"])
    if c.button("Approved", key=f"ok_{brand}"):
        _mark(brand, "approved"); st.rerun()
    if d.button("Needs invoice", key=f"inv_{brand}"):
        _mark(brand, "invoice"); st.rerun()
    if e.button("Denied", key=f"no_{brand}"):
        _mark(brand, "denied"); st.rerun()
