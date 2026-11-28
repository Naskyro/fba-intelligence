"""Initialize the 2-week paper trading experiment.

Seeds the $1,000 portfolio with the latest scan candidates.
Source prices are set at 80% of max_cogs (the price you'd need to pay
to clear our 30% ROI hurdle with margin of safety).

This tests the AMAZON side of the trade:
  - Do BB prices hold over 14 days?
  - Does Amazon jump on the listing?
  - Does competition increase?
  - Was the monthly-sold estimate real?

If Amazon prices hold: the deal would have worked IF you found the item.
If Amazon prices drop or Amazon jumps on: the deal would have failed.
That's what 2 weeks of paper trading teaches us.

Usage:
    python scripts/init_paper_trade.py           # initialize with current candidates
    python scripts/init_paper_trade.py --reset   # wipe and restart
"""
from __future__ import annotations

import argparse, json, sys
from datetime import date
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.core.paper_trading.portfolio import Portfolio

# How conservative to be with the hypothetical source price
# 0.80 = source at 80% of max_cogs (leaves 20% margin of safety on top of 30% ROI floor)
SOURCE_PRICE_RATIO = Decimal("0.80")

FBA_TIERS = [(4,3.06),(8,3.15),(12,3.61),(16,4.35),(20,5.10),(48,6.75)]

def fba_fee(oz: float) -> float:
    for lim, fee in FBA_TIERS:
        if oz <= lim: return fee
    return 9.73

def _load_candidates() -> list[dict]:
    files = sorted((REPO / "digests").glob("scan_*.json"), reverse=True)
    if not files:
        print("No scan files found. Run: python scripts/live_scan.py --budget 400")
        return []
    data = json.loads(files[0].read_text(encoding="utf-8"))
    scored = data.get("all_scored") or []
    cands  = [r for r in scored if r.get("decision") in ("CANDIDATE","BUY")]
    cands.sort(key=lambda r: -(float(r.get("max_cogs") or 0)/float(r.get("P") or 1)))
    return cands

def initialize(reset: bool = False) -> None:
    if reset:
        port_file = REPO / "digests" / "portfolio.json"
        if port_file.exists():
            port_file.unlink()
            print("Portfolio reset.")

    portfolio = Portfolio.load()
    if portfolio.positions:
        print(f"Portfolio already has {len(portfolio.positions)} positions.")
        print("Use --reset to wipe and restart.")
        return

    candidates = _load_candidates()
    if not candidates:
        return

    print(f"\nFBA Intelligence — 2-Week Paper Trade Initialization")
    print(f"Start date  : {date.today()}")
    print(f"End date    : 14 days from today")
    print(f"Budget      : $1,000.00")
    print(f"Source model: hypothetical (80% of max_cogs = buy at clearance/liquidation)")
    print(f"Purpose     : test Amazon price stability, not Walmart scraping")
    print()

    # Separate gated (hypothetical) vs ungated (realistic)
    GATED_ASINS = {
        "B0GS3Z1X2Q": "Electronics (gated - Xbox)",
        "B0DHY92HBL": "Video Games (gated - PS)",
        "B0DHY8DC6R": "Video Games (gated - PS)",
        "B0CQKLDWY8": "Video Games (gated - PS)",
        "B0CQKL4YTB": "Video Games (gated - PS)",
        "B0H9T4JBF7": "Video Games (gated - Switch)",
    }

    bought = []
    skipped_print = []

    for r in candidates:
        asin   = r.get("asin","")
        P      = float(r.get("P") or 0)
        mc     = float(r.get("max_cogs") or 0)
        m30    = float(r.get("my_30d") or 0)
        wt     = float(r.get("weight_oz") or 16)
        cat    = r.get("category","")
        title  = (r.get("title") or asin)[:55].encode("ascii","replace").decode()

        if P <= 0 or mc <= 0:
            continue

        # Source price = 80% of max_cogs (hypothetical clearance/liquidation price)
        src   = round(float(SOURCE_PRICE_RATIO * Decimal(str(mc))), 2)
        ref   = round(P * 0.15, 2)
        fba   = fba_fee(wt)
        fees  = round(ref + fba, 2)
        payout= round(P - fees, 2)
        profit= round(payout - src, 2)
        roi   = round(profit / src * 100, 1) if src > 0 else 0

        gated_note = GATED_ASINS.get(asin, "")
        gated      = bool(gated_note)

        # For the paper trade: include ALL candidates but flag gated ones
        # (we still want to watch their Amazon prices to understand the opportunity)
        pos = portfolio.try_buy(
            asin=asin, title=title, category=cat,
            source_cost=src, sell_price=P,
            fees=fees, max_cogs=mc,
            is_estimate=True,
        )

        if pos:
            tag = "[HYPOTHETICAL - GATED]" if gated else "[REALISTIC SCENARIO]"
            source_note = f"hypothetical clearance @ ${src:.2f} (80% of max_cogs ${mc:.2f})"
            print(f"  {tag} {asin}  x{pos.qty} units")
            print(f"    Source : {source_note}")
            print(f"    Sell   : ${P:.2f} BB -> payout ${payout:.2f} -> profit ${profit:.2f}/unit")
            print(f"    ROI    : {roi}%  |  my_30d: {m30:.0f} units  |  {title}")
            if gated_note:
                print(f"    NOTE   : {gated_note} — tracking Amazon prices only, do NOT source yet")
            print()
            bought.append(asin)
        else:
            skipped_print.append(asin)

    portfolio.save()
    print(f"{'='*65}")
    print(f"Portfolio initialized: {len(bought)} positions, ${portfolio.budget_remaining:.2f} remaining")
    print()
    print("What happens next (automated daily at 8AM):")
    print("  1. Keepa snapshots current Amazon BB prices for all positions")
    print("  2. Marks-to-market: calculates unrealized P&L")
    print("  3. Writes digest to digests/YYYY-MM-DD.txt")
    print("  4. At Day 14: generates final P&L report")
    print()
    print("Dashboard: http://127.0.0.1:8501 -> Page 7 Candidates / Page 8 Scoreboard")
    print()
    print("To run a manual daily update now:")
    print("  python scripts/daily_runner.py")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--reset", action="store_true", help="Wipe portfolio and restart")
    args = p.parse_args()
    initialize(reset=args.reset)
