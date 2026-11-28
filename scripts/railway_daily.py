"""Railway daily cron job — scan + portfolio snapshot.

Runs once per day via Railway cron service.
Set the cron schedule in Railway dashboard to: 0 8 * * * (8AM UTC)
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

def main():
    log.info("=== Railway daily cron START ===")

    # Step 1: Wide product scan across 20 categories
    try:
        log.info("Step 1: Running live scan (500 tokens, 20 categories, $20-$50)")
        from scripts.live_scan import run_scan
        candidates = run_scan(budget=500)
        log.info(f"Scan complete: {len(candidates)} candidates")
    except Exception as exc:
        log.error(f"Scan failed: {exc}")

    # Step 2: Portfolio snapshot (mark open positions to market)
    try:
        log.info("Step 2: Portfolio snapshot")
        from scripts.daily_runner import run_snapshot_only
        run_snapshot_only()
        log.info("Snapshot complete")
    except Exception as exc:
        log.error(f"Snapshot failed: {exc}")

    log.info("=== Railway daily cron DONE ===")


if __name__ == "__main__":
    main()
