"""Score the ungate queue: count small sellers on each gated brand's listing (Keepa ~10/brand + 1/seller).
Usage: python scripts/ungate_signals.py [--brands 30]"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

from scripts import live_scan as ls  # noqa: E402
from app.providers.keepa.client import KeepaClient  # noqa: E402
from app.providers.keepa.rate_limiter import KeepaRateLimiter  # noqa: E402
from app.providers.keepa.token_accounting import BudgetLedger  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--brands", type=int, default=30)
    a = ap.parse_args()
    ledger = BudgetLedger(total_budget=a.brands * 10 + 200)
    with KeepaClient(ledger=ledger, rate_limiter=KeepaRateLimiter(plan_rate=ls.settings.keepa_plan_rate)) as client:
        ls._ungate_signals(client, ledger, max_brands=a.brands)
    print("Done — open the Ungate Queue page.")
