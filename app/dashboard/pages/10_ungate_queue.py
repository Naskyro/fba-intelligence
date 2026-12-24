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
    if not v.get("approval_url") or not v.get("gated"):   # partly-open brands still have gated products to apply for
        return False
    status = v.get("ungate_status")
    if status in ("approved", "denied", "tcode") or (v.get("tcode") and not status):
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


# Eligibility is per product: a brand is only "open" if every product checked so far was eligible.
approved = sorted((b for b, v in stats.items()
                   if v.get("ungate_status") == "approved" or (v.get("eligible") and not v.get("gated"))),
                  key=lambda b: -stats[b].get("eligible", 0))
partial = sorted((b for b, v in stats.items()
                  if v.get("eligible") and v.get("gated") and v.get("ungate_status") != "approved"),
                 key=lambda b: -stats[b]["eligible"] / (stats[b]["eligible"] + stats[b]["gated"]))
queue = sorted(((b, v) for b, v in stats.items() if _visible(v)),
               key=lambda kv: (kv[1].get("source") != "auto-ungate list", -_likelihood(kv[1])[1], -kv[1]["gated"]))
done = {s: sum(1 for v in stats.values() if v.get("ungate_status") == s) for s in ("approved", "invoice", "denied")}

st.markdown("## 🔓 Brand Foundation & Ungate Queue")
st.caption("Stage 1 (first 1–6 weeks): sell brands Amazon already lets you sell, build FBA sales across several "
           "niches, and more brands open up on their own. 20% ROI — even break-even — is fine here; the goal is sales history.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Open brands", len(approved), help=f"Goal: {FOUNDATION_GOAL}+ before focusing on sourcing. "
          f"{len(partial)} more are partly open.")
c2.metric("To try", len(queue))
c3.metric("Needs invoice", done["invoice"])
c4.metric("Denied", done["denied"])
st.progress(min(1.0, len(approved) / FOUNDATION_GOAL),
            text=f"Foundation: {len(approved)}/{FOUNDATION_GOAL} open brands ({len(partial)} partly open)")

st.markdown("### ✅ Brands open to you")
st.caption("Every product checked so far was eligible. Eligibility is per product, so still confirm each ASIN "
           "in Seller Amp before buying.")
if approved:
    st.markdown(" · ".join(f"**{b}** ({stats[b].get('eligible', 0)})" for b in approved[:80]))
else:
    st.info("None fully confirmed yet — run `python scripts/small_seller_mine.py` in the Railway console.")
if partial:
    st.markdown("#### ◐ Partly open")
    st.caption("Some products in these brands are eligible for you and some are gated (often by category). "
               "Only buy products that show Eligible: Yes.")
    st.markdown(" · ".join(f"{b} ({stats[b]['eligible']}/{stats[b]['eligible'] + stats[b]['gated']} open)"
                           for b in partial[:80]))

_rep = load_json(BRAND_STATS.parent / "eligible_report.json", {})
st.markdown("### 🛍️ Everything you can sell")
if not _rep:
    st.info("Run `python scripts/eligible_report.py` in the Railway console — it checks every ASIN the app knows "
            "about (profit targets, auto-ungate list, past scans) against your account.")
else:
    _el = _rep.get("eligible", [])
    m1, m2, m3 = st.columns(3)
    m1.metric("Eligible ASINs", len(_el))
    m2.metric("Brands", len(_rep.get("brands", [])))
    m3.metric("Checked", _rep.get("checked", 0))
    st.caption("Reverse-search keywords — paste into TA keyword search or store search boxes:")
    st.text_area("Keywords", "\n".join(_rep.get("keywords", [])), height=180, label_visibility="collapsed")
    import csv as _csv, io as _io
    _buf = _io.StringIO()
    _w = _csv.DictWriter(_buf, fieldnames=["asin", "brand", "title", "max_buy", "source"])
    _w.writeheader(); _w.writerows(_el)
    st.download_button("Download eligible ASINs (CSV)", _buf.getvalue(), file_name="eligible_asins.csv", mime="text/csv")
    _tg = [r for r in _el if r.get("max_buy") not in ("", None)]
    if _tg:
        st.caption("Profit targets you can sell — buy only at or under max buy (tax included):")
        st.dataframe([{"ASIN": r["asin"], "Max buy": r["max_buy"], "Brand": r["brand"], "Title": r["title"][:70]}
                      for r in _tg], use_container_width=True, hide_index=True)

with st.expander("📥 Import an auto-ungate ASIN list (spreadsheet of ASINs others got instant approval on)"):
    st.caption("Upload a .xlsx, .csv or .txt containing ASINs (e.g. the free Fields of Profit list). Then run "
               "`python scripts/import_asins.py` in the Railway console — it checks each one against your account "
               "(free) and puts the ones you can apply for at the top of 'Brands to try'.")
    up = st.file_uploader("ASIN list", type=["xlsx", "csv", "txt"], key="asin_list")
    if up is not None:
        from scripts.import_asins import PENDING, extract_asins
        found = extract_asins(up.getvalue(), up.name)
        st.write(f"Found **{len(found)}** ASINs.")
        if found and st.button("Save for checking", type="primary"):
            save_json(PENDING, found)
            st.success(f"Saved {len(found)} ASINs. Now run `python scripts/import_asins.py` in the Railway console.")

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
        a.markdown(f"**{name}**  \n<span style='color:#8a8197'>{v['gated']}/{v['checked']} top listings gated "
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

tcode = sorted((b for b, v in stats.items()
                if v.get("approval_url") and (v.get("ungate_status") == "tcode"
                                              or (v.get("tcode") and v.get("ungate_status") not in ("approved", "denied", "invoice")))),
               key=lambda b: -stats[b].get("gated", 0))
st.markdown("### 🏷️ T-code (Transparency) products")
st.caption("Amazon asks: 'Will every unit you ship have Transparency serial barcodes?' Sellable only if each box has "
           "the 'T' 2D barcode or an 'SN' serial code next to the UPC. Buy one, check it, then answer Yes. Units "
           "without codes are rejected at the warehouse.")
if tcode:
    for b in tcode:
        v = stats[b]
        a1, b1, c1_, d1 = st.columns([3, 1.1, 1.1, 1.3])
        a1.markdown(f"**{b}**  ·  <span style='color:#8a8197'>{v.get('gated', 0)} products</span>", unsafe_allow_html=True)
        b1.link_button("Apply ↗", _new_condition(v["approval_url"]), type="primary")
        if c1_.button("Approved", key=f"tok_{b}"):
            _mark(b, "approved"); st.rerun()
        if d1.button("No T-code", key=f"tno_{b}"):
            _mark(b, "denied"); st.rerun()
else:
    st.caption("None flagged yet. When an Apply page shows the Transparency question, click **Needs T-code** on that "
               "brand below and it moves here.")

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
    color = {"High": "#1f9d61", "Medium": "#c98a00"}.get(lk, "#8a8197")
    asin = _asin(v["approval_url"])
    a, b, c, d, t, e, f = st.columns([3, 1.1, 1.1, 1.1, 1.3, 1.3, 1])
    a.markdown(f"**{brand}**  \n<span style='color:{color}'>{'⭐ auto-ungate list · ' if v.get('source') == 'auto-ungate list' else ''}{lk} odds · {n} small sellers</span> · "
               f"<span style='color:#8a8197'>{v['gated']} products blocked</span>", unsafe_allow_html=True)
    b.link_button("Apply ↗", _new_condition(v["approval_url"]), type="primary")
    if asin:
        c.link_button("Listing ↗", f"https://www.amazon.com/dp/{asin}")
    if d.button("Approved", key=f"ok_{brand}"):
        _mark(brand, "approved"); st.rerun()
    if t.button("Needs T-code", key=f"tc_{brand}"):
        _mark(brand, "tcode"); st.rerun()
    if e.button("Needs invoice", key=f"inv_{brand}"):
        _mark(brand, "invoice"); st.rerun()
    if f.button("Denied", key=f"no_{brand}"):
        _mark(brand, "denied"); st.rerun()
