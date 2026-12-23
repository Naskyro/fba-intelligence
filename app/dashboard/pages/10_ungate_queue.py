"""Ungate queue: brand-foundation workflow — approved brands list + brands to try, with one-click links."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import streamlit as st

st.set_page_config(page_title="Ungate Queue | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
from app.core.persist import load_json, save_json

BRAND_STATS = Path(__file__).resolve().parents[3] / "digests" / "brand_eligibility.json"
INVOICE_WAIT_DAYS = 60
FOUNDATION_GOAL = 10
CATEGORY_GATES = BRAND_STATS.parent / "category_gates.json"

stats = load_json(BRAND_STATS, {})
now = time.time()


def _new_condition(url: str) -> str:
    """Force condition=New on Amazon's approval link (restricted brands often auto-approve for New)."""
    parts = urlsplit(url)
    q = dict(parse_qsl(parts.query))
    q["itemcondition"] = "new"
    return urlunsplit(parts._replace(query=urlencode(q)))


def _asin(url: str) -> str:
    m = re.search(r"asin=([A-Z0-9]{10})", url or "")
    return m.group(1) if m else ""


def _visible(v: dict) -> bool:
    if not v.get("approval_url") or not v.get("gated") or v.get("eligible"):
        return False
    status = v.get("ungate_status")
    if status in ("approved", "denied"):
        return False
    return not (status == "invoice" and now - v.get("ungate_ts", 0) < INVOICE_WAIT_DAYS * 86400)


def _likelihood(v: dict) -> tuple[str, int]:
    """More small sellers on a brand = accounts like yours got in easily (often one click)."""
    n = len(v.get("small_sellers") or [])
    return ("High" if n >= 3 else "Medium" if n >= 1 else "Unknown"), n


def _mark(brand: str, status: str) -> None:
    stats[brand]["ungate_status"] = status
    stats[brand]["ungate_ts"] = time.time()
    save_json(BRAND_STATS, stats)


approved = sorted((b for b, v in stats.items() if v.get("eligible") or v.get("ungate_status") == "approved"),
                  key=lambda b: -len(stats[b].get("small_sellers") or []))
queue = sorted(((b, v) for b, v in stats.items() if _visible(v)),
               key=lambda kv: (-_likelihood(kv[1])[1], -kv[1]["gated"]))
done = {s: sum(1 for v in stats.values() if v.get("ungate_status") == s) for s in ("approved", "invoice", "denied")}

st.markdown("## 🔓 Brand Foundation & Ungate Queue")
st.caption("Stage 1 (first 1–6 weeks): sell brands Amazon already lets you sell, build FBA sales across several "
           "niches, and more brands open up on their own. 20% ROI — even break-even — is fine here; the goal is sales history.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Approved brands", len(approved), help=f"Goal: {FOUNDATION_GOAL}+ before focusing on sourcing")
c2.metric("To try", len(queue))
c3.metric("Needs invoice", done["invoice"])
c4.metric("Denied", done["denied"])
st.progress(min(1.0, len(approved) / FOUNDATION_GOAL),
            text=f"Foundation: {len(approved)}/{FOUNDATION_GOAL} approved brands")

st.markdown("### ✅ Your approved brands")
if approved:
    st.caption("Sourcing targets: the daily scan and deal searches look here first. Search these brands in TA or at "
               "Walmart/Target/Costco.")
    st.markdown(" · ".join(f"**{b}**" for b in approved[:80]))
else:
    st.info("None recorded yet — run `python scripts/small_seller_mine.py` in the Railway console.")

cats = load_json(CATEGORY_GATES, {})
st.markdown("### 🗂️ Categories")
if not cats:
    st.info("No category sweep yet — run `python scripts/category_sweep.py` in the Railway console (~300 Keepa tokens).")
else:
    open_c = sorted(n for n, v in cats.items() if v.get("verdict") == "open" or v.get("ungate_status") == "approved")
    st.caption("Category approvals unlock far more than a single brand (like your Plush and Collectible Cards wins).")
    st.markdown("**Open to you:** " + (", ".join(open_c) or "none yet"))
    to_try = sorted(((n, v) for n, v in cats.items()
                     if v.get("approval_url") and v.get("verdict") in ("gated", "mixed")
                     and v.get("ungate_status") not in ("approved", "denied")
                     and not (v.get("ungate_status") == "invoice" and now - v.get("ungate_ts", 0) < INVOICE_WAIT_DAYS * 86400)),
                    key=lambda kv: (kv[1]["verdict"] != "gated", -kv[1].get("gated", 0)))
    for name, v in to_try:
        a, b, c, d, e, f = st.columns([3, 1.1, 1.1, 1.1, 1.3, 1])
        a.markdown(f"**{name}**  \n<span style='color:#7a8494'>{v['gated']}/{v['checked']} top listings gated "
                   f"({v['verdict']}) · {v.get('reason', '')[:70]}</span>", unsafe_allow_html=True)
        b.link_button("Apply ↗", _new_condition(v["approval_url"]), type="primary")
        if v.get("sample_asin"):
            c.link_button("Listing ↗", f"https://www.amazon.com/dp/{v['sample_asin']}")
        for col, label, status in ((d, "Approved", "approved"), (e, "Needs docs", "invoice"), (f, "Denied", "denied")):
            if col.button(label, key=f"cat_{status}_{name}"):
                cats[name]["ungate_status"] = status
                cats[name]["ungate_ts"] = time.time()
                save_json(CATEGORY_GATES, cats)
                st.rerun()
    hard = sorted(n for n, v in cats.items() if v.get("verdict") == "hard")
    if hard:
        st.caption("Not accepting applications right now: " + ", ".join(hard))

st.markdown("### 🎯 Brands to try")
st.markdown(
    "1. Click **Apply ↗** — it opens Amazon's approval page with the condition already set to **New**.  \n"
    "2. Click **Submit / Request approval**. If Amazon approves **instantly**, mark **Approved**.  \n"
    "3. If it asks for invoices or documents, back out and mark **Needs invoice** (hidden 60 days).  \n"
    "Never upload receipts or edited invoices. Green = several small sellers already carry it (best odds).")
if not queue:
    st.info("Nothing to try yet. Run a scan, small-seller mining or a TA import — gated brands get added here.")
    st.stop()

for brand, v in queue[:60]:
    lk, n = _likelihood(v)
    color = {"High": "#5fe0a0", "Medium": "#f4c76a"}.get(lk, "#7a8494")
    asin = _asin(v["approval_url"])
    a, b, c, d, e, f = st.columns([3, 1.1, 1.1, 1.1, 1.3, 1])
    a.markdown(f"**{brand}**  \n<span style='color:{color}'>{lk} odds · {n} small sellers</span> · "
               f"<span style='color:#7a8494'>{v['gated']} products blocked</span>", unsafe_allow_html=True)
    b.link_button("Apply ↗", _new_condition(v["approval_url"]), type="primary")
    if asin:
        c.link_button("Listing ↗", f"https://www.amazon.com/dp/{asin}")
    if d.button("Approved", key=f"ok_{brand}"):
        _mark(brand, "approved"); st.rerun()
    if e.button("Needs invoice", key=f"inv_{brand}"):
        _mark(brand, "invoice"); st.rerun()
    if f.button("Denied", key=f"no_{brand}"):
        _mark(brand, "denied"); st.rerun()
