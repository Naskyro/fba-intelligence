"""Railway daily cron job — scan + portfolio snapshot + DB persistence.

Runs once per day via Railway cron service (0 8 * * *).
Every scan result is saved to the DB so the system builds a track record
over time and can identify which categories/products consistently perform.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def _save_scan_to_db(all_scored: list) -> None:
    """Persist every scored product to scan_result table for learning."""
    if not all_scored:
        return
    try:
        from app.database.session import get_session
        from app.database.models import ScanResult
        now = datetime.now(timezone.utc)
        saved = 0
        with get_session() as session:
            for r in all_scored:
                row = ScanResult(
                    scan_date=now,
                    asin=r.get("asin", ""),
                    title=r.get("title"),
                    category=r.get("category"),
                    decision=r.get("decision", "REJECT"),
                    bb_price=r.get("P"),
                    max_cogs=r.get("max_cogs"),
                    roi_pct=r.get("roi_today"),
                    monthly_sold=r.get("monthly_sold") or r.get("my_30d"),
                    fba_sellers=r.get("count_new") or r.get("competitive_fba"),
                    amazon_on_listing=bool(r.get("amazon_on_listing")),
                    filter_reasons=r.get("reasons") or [],
                    price_at_find=r.get("P"),
                )
                session.add(row)
                saved += 1
            session.commit()
        log.info(f"Saved {saved} scan results to DB")
    except Exception as exc:
        log.warning(f"Could not save to DB (non-fatal): {exc}")


def _update_price_tracking() -> None:
    """Check if candidates from 7 and 14 days ago held their price."""
    try:
        from app.database.session import get_session
        from app.database.models import ScanResult
        import sqlalchemy as sa
        from app.providers.keepa.client import KeepaClient
        from app.config.settings import get_settings

        settings = get_settings()
        if not settings.keepa_live_permitted:
            return

        from app.providers.keepa.token_accounting import BudgetLedger
        from app.providers.keepa.rate_limiter import KeepaRateLimiter

        now = datetime.now(timezone.utc)

        with get_session() as session:
            # Find candidates that need 7d or 14d price check
            rows = session.execute(
                sa.text("""
                    SELECT id, asin, price_at_find, scan_date
                    FROM scan_result
                    WHERE decision IN ('CANDIDATE','BUY')
                      AND price_at_find IS NOT NULL
                      AND (
                          (price_7d IS NULL  AND scan_date <= now() - interval '7 days')
                       OR (price_14d IS NULL AND scan_date <= now() - interval '14 days')
                      )
                    LIMIT 20
                """)
            ).fetchall()

            if not rows:
                log.info("No price tracking updates needed")
                return

            asins = [r.asin for r in rows]
            log.info(f"Checking current prices for {len(asins)} tracked candidates")

            # ~1 token per ASIN (stats only, no history)
            prices = {}
            with KeepaClient(ledger=BudgetLedger(total_budget=len(asins) * 2 + 5),
                             rate_limiter=KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)) as client:
                resp = client.get_products(asins, history=False, stats=1)
            for p in resp.get("products") or []:
                bb = (p.get("stats") or {}).get("buyBoxPrice")
                if isinstance(bb, int) and bb > 0:
                    prices[p["asin"]] = bb / 100

            for row in rows:
                current = prices.get(row.asin)
                if current is None:
                    continue
                age_days = (now - row.scan_date.replace(tzinfo=timezone.utc)).days
                pct_change = abs(current - float(row.price_at_find)) / float(row.price_at_find) if row.price_at_find else 0
                held = pct_change < 0.15  # price within 15% = held

                update = {}
                if age_days >= 14 and row.price_14d is None:
                    update["price_14d"] = current
                    update["price_held"] = held
                elif age_days >= 7 and row.price_7d is None:
                    update["price_7d"] = current

                if update:
                    session.execute(
                        sa.text("UPDATE scan_result SET " +
                                ", ".join(f"{k}=:{k}" for k in update) +
                                " WHERE id=:id"),
                        {**update, "id": row.id}
                    )
            session.commit()
            log.info("Price tracking updated")
    except Exception as exc:
        log.warning(f"Price tracking update failed (non-fatal): {exc}")


def main():
    log.info("=== Railway daily cron START ===")

    all_scored = []

    # Step 1: Wide product scan across all categories — use full configured budget
    try:
        from app.config.settings import get_settings as _gs
        _budget = _gs().keepa_token_budget or 1000
        log.info(f"Step 1: Running live scan ({_budget} tokens, all categories, $20-$50)")
        from scripts.live_scan import run_scan
        result = run_scan(budget=_budget)
        # run_scan may return candidates only or full scored list
        if isinstance(result, dict):
            all_scored = result.get("all_scored") or result.get("candidates") or []
        else:
            all_scored = result or []
        candidates = [r for r in all_scored if r.get("decision") in ("CANDIDATE", "BUY")]
        log.info(f"Scan complete: {len(candidates)} candidates out of {len(all_scored)} scored")
    except Exception as exc:
        log.error(f"Scan failed: {exc}")

    # Step 2: Save ALL scored products to DB (builds the learning dataset)
    _save_scan_to_db(all_scored)

    # Step 3: Update price tracking for older candidates
    _update_price_tracking()

    # Step 4: Portfolio snapshot (mark open positions to market)
    try:
        log.info("Step 4: Portfolio snapshot")
        from scripts.daily_runner import run_snapshot_only
        run_snapshot_only()
        log.info("Snapshot complete")
    except Exception as exc:
        log.error(f"Snapshot failed: {exc}")

    log.info("=== Railway daily cron DONE ===")


if __name__ == "__main__":
    main()
