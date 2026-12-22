"""RA Candidates — fully automatic ranking, pricing, and sourcing guidance."""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import json
from decimal import Decimal, ROUND_HALF_UP

import streamlit as st

st.set_page_config(page_title="Candidates | FBA Intelligence", layout="wide")
from app.dashboard.ui import apply_theme; apply_theme()
st.markdown("## 🏆 Top RA Candidates")
st.caption("Automatically ranked by profit potential. No manual input needed.")

from app.providers.seller_amp.links import build_sas_url
from app.providers.amazon_sp.catalog import store_links

REPO    = Path(__file__).resolve().parents[3]
DIGESTS = REPO / "digests"
CENT    = Decimal("0.01")
from app.config.settings import get_settings as _gs
SALES_TAX = _gs().sales_tax_rate   # add tax to cost of goods; never also as a Seller Amp fee

# ── Where to look by category ───────────────────────────────────────────────
_SOURCE_HINTS = {
    "kitchen":           "Walmart, Target, TJ Maxx",
    "home":              "Walmart, HomeGoods, Target",
    "bedding":           "Walmart, Target, Burlington",
    "sports":            "Walmart, Dick's Sporting Goods, Target",
    "outdoor":           "Walmart, Dick's Sporting Goods",
    "fitness":           "Walmart, Target, Dick's Sporting Goods",
    "tools":             "Walmart, Home Depot, Lowe's",
    "office":            "Walmart, Staples, Target",
    "baby":              "Walmart, Target, Burlington",
    "toys":              "Walmart, Target, Five Below",
    "arts":              "Walmart, Michaels, Target",
    "musical":           "Walmart, Guitar Center",
    "luggage":           "TJ Maxx, Marshalls, Walmart",
    "automotive":        "Walmart, AutoZone, O'Reilly",
    "health":            "Walmart, CVS, Target",
    "industrial":        "Walmart, Home Depot",
    "patio":             "Walmart, Home Depot, Target",
    "pet":               "Walmart, PetSmart, Target",
    "gaming":            "Walmart, Target, Best Buy",
}

def _source_hint(category: str) -> str:
    cat = (category or "").lower()
    for key, hint in _SOURCE_HINTS.items():
        if key in cat:
            return hint
    return "Walmart, Target, TJ Maxx"

def _fba_fee(weight_oz: float) -> Decimal:
    if weight_oz <= 4:   return Decimal("3.06")
    if weight_oz <= 8:   return Decimal("3.15")
    if weight_oz <= 12:  return Decimal("3.61")
    if weight_oz <= 16:  return Decimal("4.35")
    if weight_oz <= 20:  return Decimal("5.10")
    if weight_oz <= 48:  return Decimal("6.75")
    return Decimal("9.73")

def _fees(P: Decimal, weight_oz: float) -> Decimal:
    return (P * Decimal("0.15")).quantize(CENT) + _fba_fee(weight_oz)

def _load_candidates() -> tuple[list[dict], str]:
    files = sorted(DIGESTS.glob("scan_*.json"), reverse=True)
    if not files:
        return [], ""
    with open(files[0], encoding="utf-8") as f:
        data = json.load(f)
    fname = files[0].stem
    all_scored = data.get("all_scored") or []
    candidates = [r for r in all_scored if r.get("decision") in ("CANDIDATE", "BUY")]
    if not candidates:
        candidates = data.get("candidates") or []
    return candidates, fname

candidates, scan_id = _load_candidates()

# Only show listings with a confirmed store offer at or under the max buy price
_checked = any(r.get("source_checked") for r in candidates)
candidates = [r for r in candidates if r.get("source_found")]
if not candidates:
    st.warning("No confirmed listings in the latest scan — no store was found selling a candidate "
               "at or under its max buy price." if _checked else
               "The latest scan didn't run store-price lookups (SERPAPI_KEY missing), so nothing is confirmed.")
    st.stop()

if not candidates:
    st.warning("No candidates yet. The daily scan runs every morning at 8AM UTC and will populate this page automatically.")
    st.info("To run a scan right now, go to Railway → fba-intelligence → Console and run:\n\n`python scripts/railway_daily.py`")
    st.stop()

# ── Enrich each candidate with auto-calculated values ───────────────────────
rows = []
for r in candidates:
    P_raw  = r.get("P") or r.get("bb_price") or 0
    mc_raw = r.get("max_cogs") or 0
    try:
        P_raw  = float(P_raw)
        mc_raw = float(mc_raw)
    except (TypeError, ValueError):
        continue
    if not P_raw or P_raw < 1:
        continue
    P      = Decimal(str(P_raw)).quantize(CENT)
    mc     = Decimal(str(mc_raw)).quantize(CENT)
    weight = float(r.get("weight_oz") or 16)
    if r.get("all_in_fees") is not None:
        fees = Decimal(str(r["all_in_fees"])).quantize(CENT)   # Amazon's exact fee quote + placement/storage/returns
    else:
        fees = _fees(P, weight)
    payout = (P - fees - Decimal(str(r.get("prep_freight") or "2.10"))).quantize(CENT)

    # Target buy price = 85% of max_cogs (leaves a margin buffer)
    target_buy = (mc * Decimal("0.85")).quantize(CENT)
    if target_buy <= 0:
        target_buy = (payout * Decimal("0.60")).quantize(CENT)

    profit = (payout - target_buy).quantize(CENT)
    roi    = (profit / target_buy * 100).quantize(Decimal("0.1")) if target_buy > 0 else Decimal("0")
    m30    = float(r.get("my_30d") or r.get("monthly_sold") or 0)
    monthly_profit = float(profit) * m30 if m30 > 0 else 0.0

    rows.append({
        "rank_score":     float(r.get("rank_score") or float(roi) * min(m30, 200)),
        "asin":           r.get("asin", ""),
        "title":          (r.get("title") or r.get("asin", "")).encode("ascii","replace").decode("ascii")[:60],
        "category":       r.get("category", ""),
        "decision":       r.get("decision", "CANDIDATE"),
        "P":              P,
        "target_buy":     target_buy,
        "max_cogs":       mc,
        "fees":           fees,
        "payout":         payout,
        "profit":         profit,
        "roi":            roi,
        "m30":            m30,
        "monthly_profit": monthly_profit,
        "weight":         weight,
        "fba_count":      r.get("count_new") or r.get("competitive_fba") or "?",
        "source_hint":    _source_hint(r.get("category", "")),
        "amazon_on":      r.get("amazon_on_listing", False),
        "gating_risk":    r.get("gating_risk", "UNKNOWN"),
        "raw":            r,
    })

rows.sort(key=lambda x: -x["rank_score"])

# ── Buy plan for the inventory budget ───────────────────────────────────────
_files = sorted(DIGESTS.glob("scan_*.json"), reverse=True)
_plan = (json.loads(_files[0].read_text(encoding="utf-8")).get("buy_plan") if _files else None) or {}
if _plan.get("lines"):
    st.markdown(f"### Buy plan — ${float(_plan['budget']):.0f} inventory budget")
    st.dataframe([{
        "Qty": ln["qty"], "ASIN": ln["asin"], "Product": ln["title"],
        "Max per unit (incl. tax)": f"${float(ln['max_unit_cost']):.2f}",
        "Max spend": f"${float(ln['spend']):.2f}", "Est. profit": f"${float(ln['est_profit']):.2f}" if ln.get("est_profit") is not None else "n/a",
    } for ln in _plan["lines"]], use_container_width=True, hide_index=True)
    st.caption(f"Allocated ${float(_plan['allocated']):.2f} · unspent ${float(_plan['remaining']):.2f}. "
               "Quantities are capped at ~1 month of your expected sales and 35% of budget per product. "
               "Buying below the max price lowers spend and raises profit.")

# ── Summary bar ─────────────────────────────────────────────────────────────
col1, col2, col3, col4 = st.columns(4)
col1.metric("Candidates found", len(rows))
col2.metric("Best ROI", f"{rows[0]['roi']}%" if rows else "-")
top_m = f"${rows[0]['monthly_profit']:.0f}/mo" if rows else "-"
col3.metric("Best monthly profit est.", top_m)
col4.metric("Scan", scan_id.replace("scan_", ""))

st.divider()

# ── Ranked candidate cards ───────────────────────────────────────────────────
for rank, row in enumerate(rows, 1):
    icon = "🥇" if rank == 1 else "🥈" if rank == 2 else "🥉" if rank == 3 else "🟢" if row["roi"] >= 30 else "🟡"
    decision_badge = "⭐ TOP PICK" if row["decision"] == "BUY" else ""

    header = f"{icon} #{rank} — {row['title']}  {decision_badge}"
    with st.expander(header, expanded=(rank <= 3)):

        # Gating risk badge — show prominently before anything else
        gating = row.get("gating_risk", "UNKNOWN")
        gating_color = {"LOW": "#5fe0a0", "MEDIUM": "#f4c76a", "HIGH": "#f47c7c", "UNKNOWN": "#9ba3b2"}.get(gating, "#9ba3b2")
        gating_msg = {
            "LOW":     "LOW GATING RISK — 3+ FBA sellers means the listing is open. Verify in Seller Amp.",
            "MEDIUM":  "MEDIUM GATING RISK — Only 2 FBA sellers. Check eligibility in Seller Amp before sourcing.",
            "HIGH":    "HIGH GATING RISK — Very few sellers. You may not be approved to list this. Check Seller Amp first.",
            "UNKNOWN": "Gating status unknown — verify in Seller Amp.",
        }.get(gating, "")
        elig = row["raw"].get("eligibility")
        if elig == "ELIGIBLE":
            gating_color, gating_msg = "#5fe0a0", "ELIGIBLE on your account (confirmed by Amazon SP-API)."
        elif elig == "ERROR":
            gating_color, gating_msg = "#f4c76a", "Amazon eligibility check failed — verify in Seller Amp."
        st.markdown(
            f'<div style="background:{gating_color}22;border:1px solid {gating_color}55;border-radius:8px;'
            f'padding:10px 14px;margin-bottom:12px;color:{gating_color};font-weight:600;">'
            f'Eligibility: {gating_msg}</div>',
            unsafe_allow_html=True,
        )

        raw = row["raw"]
        if raw.get("bb_winners_90") is not None:
            trend = raw.get("seller_trend_pct")
            trend_txt = f"{trend:+d}% vs 90d avg" if trend is not None else "n/a"
            names = ", ".join(raw.get("bb_seller_names") or []) or "not looked up"
            st.markdown(
                f'<div style="background:#161b25;border:1px solid #252d3d;border-radius:8px;padding:10px 14px;margin-bottom:12px;">'
                f'<b>Buy Box ownership (90d)</b> &nbsp; {raw["bb_winners_90"]} sellers rotating &nbsp;|&nbsp; '
                f'top seller {raw.get("top_seller_share")}% &nbsp;|&nbsp; Amazon {raw.get("amazon_bb_share")}% &nbsp;|&nbsp; '
                f'offer count {trend_txt}<br><span style="color:#7a8494;font-size:0.8rem;">Winning sellers: {names}</span></div>',
                unsafe_allow_html=True,
            )
        shelf = float(row["max_cogs"]) / (1 + SALES_TAX)
        sugg = raw.get("suggested_price")
        tip = (f" &nbsp;|&nbsp; <b>List at ${float(sugg):.2f}</b> — mostly FBM sellers, FBA gets Buy Box priority"
               if sugg and float(sugg) > float(row["P"]) + 0.01 else "")
        st.markdown(
            f'<div style="background:#161b25;border:1px solid #252d3d;border-radius:8px;padding:10px 14px;margin-bottom:12px;">'
            f'<b>Max shelf price ${shelf:.2f}</b> before ~{SALES_TAX:.0%} sales tax (tax counts as cost){tip}</div>',
            unsafe_allow_html=True,
        )
        for w in raw.get("warnings") or []:
            st.warning(w)
        if raw.get("pl_warning"):
            st.warning(raw["pl_warning"])

        # Action box — the most important info first
        st.markdown(f"""
| | |
|---|---|
| **Where to look** | {row['source_hint']} — use the search links below |
| **Most you can pay** | **${float(row['max_cogs']):.2f}** incl. tax (break-even for our profit rules — *not* a price we found) |
| **Aim to pay** | **${float(row['target_buy']):.2f} or less** (15% safety cushion) |
| **Sell it at** | **${float(row['P']):.2f}** (current Amazon Buy Box) |
| **Your profit** | **${float(row['profit']):.2f} per unit** |
| **ROI** | **{row['roi']}%** |
| **Est. monthly profit** | **${row['monthly_profit']:.0f}** (at ~{row['m30']:.0f} units/mo sold) |
""")

        if row["amazon_on"]:
            st.warning("⚑ Amazon is currently on this listing — higher risk. Verify in Seller Amp before sourcing.")

        st.divider()

        # Price health — what Seller Amp would show about price history
        stab = row["raw"].get("price_stability_pct")
        avg90 = row["raw"].get("bb_avg_90")
        low90 = row["raw"].get("bb_low_90")
        stab_color = "#5fe0a0" if stab and stab >= 85 else "#f4c76a" if stab and stab >= 70 else "#f47c7c"
        stab_label = "Stable" if stab and stab >= 85 else "Moderate" if stab and stab >= 70 else "Volatile"

        st.markdown(
            f'<div style="background:#0d1f14;border:1px solid {stab_color}44;border-radius:8px;'
            f'padding:10px 14px;margin-bottom:12px;">'
            f'<span style="color:{stab_color};font-weight:700;">Price History ({stab_label})</span>'
            f'&nbsp;&nbsp;'
            f'Current: <b>${float(row["P"]):.2f}</b> &nbsp;|&nbsp; '
            f'90d avg: <b>${float(avg90):.2f}</b> &nbsp;|&nbsp; '
            f'90d low: <b>${float(low90):.2f}</b> &nbsp;|&nbsp; '
            f'Stability: <b style="color:{stab_color}">{stab}%</b>'
            f'</div>' if avg90 and low90 and stab else
            '<div style="background:#1e1a0d;border:1px solid #f4c76a44;border-radius:8px;padding:10px 14px;margin-bottom:12px;color:#f4c76a;">No 90-day price history — price trend unknown</div>',
            unsafe_allow_html=True,
        )

        # Fee breakdown
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Amazon BB price", f"${float(row['P']):.2f}")
        c2.metric("FBA + referral fees", f"${float(row['fees']):.2f}")
        c3.metric("Your payout", f"${float(row['payout']):.2f}")
        c4.metric("Max you can pay", f"${float(row['max_cogs']):.2f}", help="Absolute ceiling — stay below target buy price")
        c5.metric("FBA competitors", str(row['fba_count']))

        st.caption(f"ASIN: `{row['asin']}` · Category: {row['category']} · Weight: {row['weight']:.1f} oz")

        sas_url = build_sas_url(
            row["asin"],
            source_cost=row["target_buy"],
            sell_price=row["P"],
        )
        st.markdown(
            f'<a href="{sas_url}" target="_blank" style="'
            f'display:inline-block;padding:10px 22px;background:#FF9900;color:white;'
            f'border-radius:6px;text-decoration:none;font-weight:bold;font-size:15px;margin-top:8px;">'
            f'✓ Verify in Seller Amp</a>',
            unsafe_allow_html=True,
        )
        st.caption("Opens Seller Amp pre-filled. Shows eligibility (green = you can sell it), live fees, and profit.")

        found = row["raw"].get("source_found")
        if found:
            st.success(f"Found at **{found['store']}** for **${found['price']:.2f}** "
                       f"(${found['landed']:.2f} with tax) — under your ${float(row['max_cogs']):.2f} max. "
                       f"[Open listing]({found['link']}) · confirm size/count match and that it's in stock.")
        elif row["raw"].get("source_checked"):
            st.info("Checked Google Shopping: no matching store listing under your max price right now. Try in-store / clearance.")
        upc = row["raw"].get("upc") or ""
        links = store_links(row["raw"].get("brand") or "", row["raw"].get("title") or row["title"],
                            row["raw"].get("model") or "", upc)
        if links:
            st.markdown("**Find a seller** — the tool has *not* checked store prices. Search below; only buy if the "
                        "shelf price + tax is at or under the max above and the item/size/count match the Amazon listing exactly.")
            st.markdown(" &nbsp;·&nbsp; ".join(f"[{name}]({url})" for name, url in links.items()))

st.divider()
st.caption("Candidates refresh automatically every morning at 8AM UTC. Rankings = ROI × monthly velocity.")
