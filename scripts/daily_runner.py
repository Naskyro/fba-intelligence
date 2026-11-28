"""Autonomous daily runner — Walmart clearance -> Keepa -> paper trade.

Correct RA workflow:
  1. Scrape Walmart clearance/rollback pages (real discounted prices)
  2. Search Keepa for each item by name to get Amazon ASIN + price/rank
  3. Score the deal (ROI >= 30%, not gated, not Amazon-dominant)
  4. Virtual buy from $1,000 paper portfolio
  5. Daily Keepa snapshot for open positions (mark-to-market)
  6. Digest written to digests/YYYY-MM-DD.txt

Usage:
    python scripts/daily_runner.py               # full daily run
    python scripts/daily_runner.py --dry-run     # scan + score, no virtual buys
    python scripts/daily_runner.py --report      # 2-week P&L report
"""
from __future__ import annotations
import argparse, json, logging, sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("daily_runner")

from app.config.settings import get_settings
from app.providers.keepa.client import KeepaClient
from app.providers.keepa.token_accounting import BudgetLedger
from app.providers.keepa.rate_limiter import KeepaRateLimiter
from app.core.paper_trading.portfolio import Portfolio
from app.providers.sourcing.walmart_clearance import scrape_clearance
from app.providers.seller_amp.links import build_sas_url

settings  = get_settings()
_FBA_TIER = [(4,3.06),(8,3.15),(12,3.61),(16,4.35),(20,5.10),(48,6.75)]

def _fees(price: float, oz: float) -> float:
    ref = price * 0.15
    for lim, fee in _FBA_TIER:
        if oz <= lim:
            return round(ref + fee, 2)
    return round(ref + 9.73, 2)


def _keepa_lookup(names: list[str], budget: int) -> dict[str, dict]:
    """Search Keepa for product names, return {name: {asin, price, rank, oz}}."""
    ledger = BudgetLedger(total_budget=budget)
    rl     = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)
    result = {}
    try:
        with KeepaClient(ledger=ledger, rate_limiter=rl) as client:
            for name in names:
                if ledger.available < 12:
                    break
                try:
                    resp = client.search_products(name[:60], domain=1)
                    prods = resp.get("products") or []
                    if not prods:
                        continue
                    p     = prods[0]
                    stats = p.get("stats") or {}
                    cur   = stats.get("current") or []
                    def _p(i):
                        v = cur[i] if isinstance(cur,list) and i<len(cur) else None
                        return v/100 if v and v>0 else None
                    bb = _p(1) or _p(4) or _p(0)
                    if not bb:
                        continue
                    wt   = (p.get("packageWeight") or 300) * 0.035274
                    rank = None
                    if isinstance(cur,list) and 25 < len(cur):
                        rank = cur[25] if cur[25] and cur[25]>0 else None
                    result[name] = {
                        "asin": p.get("asin",""),
                        "title": (p.get("title") or "")[:60],
                        "bb_price": bb,
                        "rank": rank,
                        "oz": max(wt, 4.0),
                        "tokensLeft": resp.get("tokensLeft"),
                    }
                    log.info("Keepa: %s → %s $%.2f rank=%s",
                             name[:30], p.get("asin",""), bb, rank)
                except Exception as exc:
                    log.warning("Keepa search error for %r: %s", name[:30], exc)
    except Exception as exc:
        log.error("Keepa client error: %s", exc)
    return result


def _snap_positions(portfolio: Portfolio) -> dict[str, float]:
    open_asins = [p.asin for p in portfolio.positions if p.status == "open"]
    if not open_asins:
        return {}
    ledger = BudgetLedger(total_budget=len(open_asins)+5)
    rl     = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)
    prices = {}
    try:
        with KeepaClient(ledger=ledger, rate_limiter=rl) as client:
            for i in range(0, len(open_asins), 20):
                resp = client.get_products(open_asins[i:i+20], history=False, stats=30)
                for prod in resp.get("products",[]):
                    asin  = prod.get("asin","")
                    stats = prod.get("stats") or {}
                    cur   = stats.get("current") or []
                    def _p(i):
                        v = cur[i] if isinstance(cur,list) and i<len(cur) else None
                        return v/100 if v and v>0 else None
                    bb = _p(1) or _p(4) or _p(0)
                    if bb:
                        prices[asin] = bb
    except Exception as exc:
        log.warning("Snap error: %s", exc)
    return prices


def _write_digest(portfolio, deals, snapshot):
    today = date.today().isoformat()
    lines = [
        f"FBA Intelligence — Daily Digest  {today}",
        "="*60, "",
        "PORTFOLIO",
        f"  Budget remaining : ${snapshot.get('budget_remaining',0):.2f}",
        f"  Open positions   : {snapshot.get('open_positions',0)}",
        f"  Unrealized P&L   : ${snapshot.get('unrealized_pnl',0):.2f}",
        f"  Realized P&L     : ${snapshot.get('realized_pnl',0):.2f}",
        f"  Total P&L        : ${snapshot.get('total_pnl',0):.2f}", "",
        "OPEN POSITIONS",
    ]
    for p in [x for x in portfolio.positions if x.status=="open"]:
        age = (date.today()-date.fromisoformat(p.buy_date)).days
        lines.append(f"  [{p.asin}] x{p.qty} @ ${p.source_cost:.2f} → ${p.sell_price:.2f}  "
                     f"ROI={p.roi_pct:.0f}%  day={age}  {p.title[:35]}")
    lines += ["", f"TODAY'S WALMART DEALS ({len(deals)} found)"]
    for d in deals[:10]:
        wm = d.get("walmart"); km = d.get("keepa")
        if not wm or not km:
            continue
        was = f" (was ${wm.was_price:.2f})" if wm.was_price else ""
        t   = (km.get("title") or "")[:45].encode("ascii","replace").decode()
        lines.append(f"  {km['asin']}  WM=${wm.price:.2f}{was} → AMZ=${km['bb_price']:.2f}  "
                     f"ROI={d.get('roi_pct',0):.0f}%  {t}")
    path = REPO/"digests"/f"{today}.txt"
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
    log.info("Digest: %s", path.name)
    return path


def run(dry_run=False):
    log.info("=== Daily Runner START  dry_run=%s ===", dry_run)
    portfolio = Portfolio.load()

    # 1. Scrape Walmart clearance
    log.info("Scraping Walmart clearance/rollback pages...")
    wm_items = scrape_clearance(max_per_page=25)
    log.info("Found %d Walmart items", len(wm_items))

    if not wm_items:
        log.warning("No Walmart items found — Playwright may be timing out")
        wm_items = []

    # 2. Keepa lookup for each Walmart item (search by name)
    names    = [w.name for w in wm_items if w.name and w.price >= 10][:40]
    name_map = {w.name: w for w in wm_items}
    keepa_data = {}
    if names and not dry_run:
        log.info("Keepa search for %d items (budget=120 tokens)...", len(names))
        keepa_data = _keepa_lookup(names, budget=120)

    # 3. Score deals and make virtual buys
    deals    = []
    new_buys = []
    for name, km in keepa_data.items():
        wm  = name_map.get(name)
        if not wm or not km.get("asin") or not km.get("bb_price"):
            continue
        asin  = km["asin"]
        bb    = km["bb_price"]
        src   = wm.price
        oz    = km.get("oz", 16)
        fees  = _fees(bb, oz)
        payout= bb - fees
        profit= payout - src
        roi   = profit / src if src > 0 else 0
        rank  = km.get("rank")

        deal = {
            "walmart": wm, "keepa": km,
            "source_cost": src, "bb_price": bb,
            "fees": fees, "payout": payout,
            "profit_per_unit": profit, "roi_pct": roi*100,
            "rank": rank,
            "sas_url": build_sas_url(asin, source_cost=Decimal(str(src)),
                                      sell_price=Decimal(str(bb))),
        }
        deals.append(deal)

        was_note = f" (was ${wm.was_price:.2f}, {wm.savings_pct:.0f}% off)" if wm.was_price else ""
        log.info("DEAL %s  WM=$%.2f%s → AMZ=$%.2f  ROI=%.0f%%  rank=%s  %s",
                 asin, src, was_note, bb, roi*100, rank,
                 (km.get("title") or "")[:35].encode("ascii","replace").decode())

        if not dry_run and roi >= 0.30 and rank and rank < 200000:
            pos = portfolio.try_buy(
                asin=asin, title=km.get("title",""),
                category="walmart_clearance",
                source_cost=src, sell_price=bb,
                fees=fees, max_cogs=float(bb * 0.50),  # max_cogs = 50% of BB
                is_estimate=False,
            )
            if pos:
                new_buys.append(pos)

    # Sort deals by ROI
    deals.sort(key=lambda d: -d.get("roi_pct", 0))

    # 4. Snap open positions
    prices   = _snap_positions(portfolio) if not dry_run else {}

    # 5. Mark to market
    if not dry_run:
        snapshot = portfolio.daily_mark_to_market(prices)
        portfolio.save()
    else:
        snapshot = {
            "budget_remaining": portfolio.budget_remaining,
            "open_positions": len([p for p in portfolio.positions if p.status=="open"]),
            "unrealized_pnl": 0, "realized_pnl": 0, "total_pnl": 0,
        }

    # 6. Digest
    _write_digest(portfolio, deals, snapshot)

    # Print summary
    print(f"\n{'='*65}")
    print(f"Walmart items scraped : {len(wm_items)}")
    print(f"Keepa matches         : {len(keepa_data)}")
    print(f"Deals found           : {len(deals)}")
    print(f"New virtual buys      : {len(new_buys)}")
    print(f"Budget remaining      : ${portfolio.budget_remaining:.2f}")
    print(f"{'='*65}")

    if deals:
        print("\nTop deals today:")
        for d in deals[:10]:
            wm = d["walmart"]; km = d["keepa"]
            was = f" ↓{wm.savings_pct:.0f}%" if wm.savings_pct else ""
            t   = (km.get("title") or "")[:45].encode("ascii","replace").decode()
            print(f"  {km['asin']}  WM=${wm.price:.2f}{was}  AMZ=${d['bb_price']:.2f}  "
                  f"ROI={d['roi_pct']:.0f}%  {t}")
            print(f"    Seller Amp: {d['sas_url']}")

    if not deals and not wm_items:
        print("\nNo Walmart items scraped. Playwright may need longer timeout or")
        print("Walmart may be blocking. Run with --dry-run to test scan only.")

    print(portfolio.summary())
    log.info("=== Daily Runner DONE ===")


def print_report():
    portfolio = Portfolio.load()
    print(portfolio.summary())
    if portfolio.daily_snapshots:
        print("\nDAILY P&L HISTORY")
        for s in portfolio.daily_snapshots:
            print(f"  {s['date']}  total=${s['total_pnl']:.2f}  "
                  f"unrealized=${s['unrealized_pnl']:.2f}  realized=${s['realized_pnl']:.2f}")


def run_snapshot_only() -> None:
    """Keepa snapshot + mark-to-market only. No Walmart scraping. No new buys."""
    log.info("=== Snapshot-Only Run START ===")
    portfolio = Portfolio.load()
    if not portfolio.positions:
        log.warning("No positions. Run init_paper_trade.py first.")
        return
    prices   = _snap_positions(portfolio)
    snapshot = portfolio.daily_mark_to_market(prices)
    portfolio.save()
    _write_digest(portfolio, [], snapshot)
    print(portfolio.summary())
    print(f"\nSnapshot complete — {len(prices)} price updates")
    for asin, price in prices.items():
        pos = next((p for p in portfolio.positions if p.asin == asin), None)
        if pos:
            cur_pnl = round((price - pos.fees - pos.source_cost) * pos.qty, 2)
            day     = (date.today() - date.fromisoformat(pos.buy_date)).days
            title   = pos.title[:35].encode("ascii","replace").decode()
            print(f"  {asin}  day={day}  BB=${price:.2f}  pnl=${cur_pnl:.2f}  {title}")
    log.info("=== Snapshot-Only Run DONE ===")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run",       action="store_true")
    p.add_argument("--report",        action="store_true")
    p.add_argument("--snapshot-only", action="store_true",
                   help="Keepa snapshot + mark-to-market only (no Walmart scrape, no new buys)")
    args = p.parse_args()
    if args.report:
        print_report()
    elif args.snapshot_only:
        run_snapshot_only()
    else:
        run(dry_run=args.dry_run)
