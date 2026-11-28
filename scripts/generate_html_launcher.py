"""Generate a one-click HTML Seller Amp launcher page.

Creates digests/sas_launcher.html — open it in Chrome (with the SAS
extension installed) and every "Analyze with SAS" button instantly pops
up the extension pre-filled with the ASIN and prices.

The page also works without the extension: buttons fall back to opening
sas.selleramp.com/sas/lookup in a new tab.

Usage:
    python scripts/generate_html_launcher.py              # latest scan
    python scripts/generate_html_launcher.py --open       # + open in browser
    python scripts/generate_html_launcher.py --cost 12.99 # pre-fill cost
"""
from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.providers.seller_amp.links import build_sas_url

DIGESTS = REPO / "digests"


def _latest_scan() -> Path | None:
    files = sorted(DIGESTS.glob("scan_*.json"), reverse=True)
    return files[0] if files else None


def _load_candidates(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    all_scored = data.get("all_scored") or []
    cands = [r for r in all_scored if r.get("decision") in ("CANDIDATE", "BUY")]
    return cands or data.get("candidates") or []


def _headroom(r: dict) -> str:
    mc = float(r.get("max_cogs") or 0)
    p  = float(r.get("P") or 1)
    return f"{mc/p:.0%}" if mc and p else "n/a"


def _badge(r: dict) -> str:
    d = r.get("decision", "?")
    color = {"CANDIDATE": "#e6a817", "BUY": "#2d8a4e"}.get(d, "#888")
    return f'<span style="background:{color};color:white;padding:2px 8px;border-radius:4px;font-size:12px;">{d}</span>'


def _amz_flag(r: dict) -> str:
    if r.get("amazon_on_listing"):
        return '<span style="background:#cc0000;color:white;padding:2px 8px;border-radius:4px;font-size:11px;">AMAZON ON LISTING</span>'
    return ""


def generate(source_cost: float | None = None) -> Path:
    scan_path = _latest_scan()
    if not scan_path:
        print("No scan file found.  Run: python scripts/live_scan.py --budget 400")
        sys.exit(1)

    candidates = _load_candidates(scan_path)
    if not candidates:
        print("No candidates in scan file.")
        sys.exit(0)

    # Sort by headroom desc
    def _sort(r):
        mc = float(r.get("max_cogs") or 0)
        p  = float(r.get("P") or 1)
        m  = float(r.get("my_30d") or 0)
        return (-(mc / p if p > 0 else 0), -m)

    candidates.sort(key=_sort)

    sc_dec = Decimal(str(source_cost)) if source_cost else None

    rows_html = ""
    for rank, r in enumerate(candidates, 1):
        asin   = r.get("asin", "")
        P      = r.get("P")
        mc     = r.get("max_cogs")
        m30    = r.get("my_30d")
        wt     = r.get("weight_oz", 16)
        title  = (r.get("title") or asin).encode("ascii", "replace").decode("ascii")
        cat    = r.get("category", "")

        sell   = Decimal(str(P)) if P else None
        sas_url = build_sas_url(asin, source_cost=sc_dec, sell_price=sell)
        amz_link = f"https://www.amazon.com/dp/{asin}"

        rows_html += f"""
        <div class="card">
          <div class="card-header">
            <span class="rank">#{rank}</span>
            {_badge(r)}
            {_amz_flag(r)}
            <code class="asin">{asin}</code>
            <span class="title">{title[:70]}</span>
          </div>
          <div class="metrics">
            <div class="metric"><label>Buy Box</label><value>${float(P):.2f}</value></div>
            <div class="metric"><label>max_cogs</label><value>${float(mc):.2f}</value></div>
            <div class="metric"><label>Headroom</label><value>{_headroom(r)}</value></div>
            <div class="metric"><label>my_30d</label><value>{float(m30):.0f} units</value></div>
            <div class="metric"><label>Weight</label><value>{wt} oz</value></div>
            <div class="metric"><label>Category</label><value>{cat}</value></div>
          </div>
          {"<div class='cost-prefill'>Source cost pre-filled: $" + f"{source_cost:.2f}" + "</div>" if source_cost else ""}
          <div class="actions">
            <!-- SAS Chrome Extension integration (official class triggers extension popup) -->
            <span class="SaSExTaP5Dc32-container">
              <a class="SaSExTaP5Dc32 sas-btn"
                 data-asin="{asin}"
                 {"data-sas_cost_price='" + f"{source_cost:.2f}" + "'" if source_cost else ""}
                 data-sas_sale_price="{float(P):.2f}"
                 href="{sas_url}"
                 target="_blank">
                <img src="https://sas.selleramp.com/images/sas-32x32.png"
                     alt="Analyze with SAS" class="disable-lazyload"
                     style="vertical-align:middle;margin-right:6px;">
                Analyze with SAS
              </a>
            </span>
            <a class="amz-btn" href="{amz_link}" target="_blank">View on Amazon</a>
          </div>
        </div>
"""

    cost_note = f"Source cost pre-filled: ${source_cost:.2f}" if source_cost else "No source cost — enter it in Seller Amp"

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>FBA Candidates — Seller Amp Launcher</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
         background:#f5f5f5; margin:0; padding:20px; color:#222; }}
  h1   {{ color:#232f3e; margin-bottom:4px; }}
  .meta {{ color:#666; font-size:13px; margin-bottom:20px; }}
  .card {{ background:white; border-radius:8px; padding:16px 20px;
           margin-bottom:14px; box-shadow:0 1px 4px rgba(0,0,0,.12); }}
  .card-header {{ display:flex; align-items:center; gap:10px; flex-wrap:wrap;
                  margin-bottom:12px; }}
  .rank  {{ font-size:18px; font-weight:700; color:#232f3e; min-width:36px; }}
  .asin  {{ font-size:14px; background:#eee; padding:2px 8px; border-radius:4px; }}
  .title {{ font-size:14px; color:#333; flex:1; }}
  .metrics {{ display:flex; gap:16px; flex-wrap:wrap; margin-bottom:12px; }}
  .metric {{ background:#f8f8f8; border-radius:6px; padding:8px 14px; min-width:90px; }}
  .metric label {{ display:block; font-size:11px; color:#666; margin-bottom:2px; }}
  .metric value {{ font-size:16px; font-weight:600; color:#232f3e; }}
  .cost-prefill {{ font-size:12px; color:#2d6a2d; background:#e6f4e6;
                   padding:4px 10px; border-radius:4px; margin-bottom:10px; }}
  .actions {{ display:flex; gap:12px; align-items:center; flex-wrap:wrap; }}
  .SaSExTaP5Dc32-container a, .sas-btn {{
    display:inline-flex; align-items:center;
    background:#FF9900; color:white; padding:9px 16px;
    border-radius:6px; text-decoration:none; font-weight:600; font-size:14px;
    border:none; cursor:pointer;
  }}
  .sas-btn:hover {{ background:#e68a00; }}
  .amz-btn {{ display:inline-block; background:#232f3e; color:white;
              padding:9px 16px; border-radius:6px; text-decoration:none;
              font-weight:600; font-size:14px; }}
  .amz-btn:hover {{ background:#37475a; }}
  .instructions {{ background:#fff8e1; border:1px solid #ffe082;
                   border-radius:8px; padding:16px 20px; margin-bottom:20px; }}
  .instructions h3 {{ margin:0 0 8px 0; color:#795548; }}
  .instructions ol {{ margin:0; padding-left:20px; }}
  .instructions li {{ margin-bottom:6px; font-size:14px; }}
</style>
</head>
<body>

<h1>FBA Intelligence — RA Candidates</h1>
<p class="meta">
  Scan: <strong>{scan_path.name}</strong> &nbsp;|&nbsp;
  {len(candidates)} candidates &nbsp;|&nbsp;
  {cost_note}
</p>

<div class="instructions">
  <h3>How to use this page</h3>
  <ol>
    <li>Open this file in <strong>Chrome</strong> with the <a href="https://selleramp.com" target="_blank">Seller Amp SAS extension</a> installed.</li>
    <li>Click <strong>Analyze with SAS</strong> — the extension pops up with the ASIN and prices pre-filled.</li>
    <li>Connect your Seller Central account in SAS → Settings to see the green/red <strong>eligibility</strong> indicator.</li>
    <li>If eligible and ROI &gt; 30%: source the product from Walmart / Target.</li>
  </ol>
  <p style="margin-top:8px;font-size:13px;color:#666;">
    No extension? The button still works — it opens sas.selleramp.com in a new tab.
  </p>
</div>

{rows_html}

<p style="font-size:12px;color:#999;margin-top:20px;">
  Generated {Path(__file__).name} | FBA Intelligence | Not investment advice.
</p>

</body>
</html>
"""

    out = DIGESTS / "sas_launcher.html"
    out.write_text(html, encoding="utf-8")
    print(f"Generated: {out}")
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--cost",  type=float, default=None, help="Source cost to pre-fill")
    p.add_argument("--open",  action="store_true",      help="Open in default browser")
    args = p.parse_args()

    out = generate(args.cost)
    if args.open:
        webbrowser.open(out.as_uri())
        print("Opened in browser.")


if __name__ == "__main__":
    main()
