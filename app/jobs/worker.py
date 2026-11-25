"""APScheduler background worker.

Run as a separate process (same codebase):
    python -m app.jobs.worker

The worker uses an in-memory job store for now.  Advisory locking via
PostgreSQL is recommended before deploying multiple instances.
"""
from __future__ import annotations

import logging
import signal
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config.logging import configure_logging
from app.config.settings import get_settings

log = logging.getLogger(__name__)

scheduler = BlockingScheduler()


def _job_discover() -> None:
    """Scheduled discovery job placeholder (Milestone 1)."""
    log.info("discovery_job_triggered")
    # Phase F: implement automated Keepa category discovery here


def _job_refresh_shortlist() -> None:
    """Scheduled shortlist refresh placeholder (Milestone 1)."""
    log.info("shortlist_refresh_triggered")
    # Phase F: refresh shortlisted products at higher frequency


def _job_retention() -> None:
    """Delete expired raw payloads (if storage is enabled)."""
    log.info("retention_job_triggered")
    settings = get_settings()
    if not settings.store_raw_payloads:
        return
    # Phase C: implement raw_payload retention enforcement here


def setup_jobs() -> None:
    """Register all scheduled jobs."""
    # Discovery: every 24 hours
    scheduler.add_job(
        _job_discover,
        trigger=IntervalTrigger(hours=24),
        id="discover",
        name="Automated category discovery",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    # Shortlist refresh: every 4 hours
    scheduler.add_job(
        _job_refresh_shortlist,
        trigger=IntervalTrigger(hours=4),
        id="refresh_shortlist",
        name="Shortlist refresh",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=1800,
    )
    # Retention: every 24 hours
    scheduler.add_job(
        _job_retention,
        trigger=IntervalTrigger(hours=24),
        id="retention",
        name="Raw payload retention enforcement",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )


def main() -> None:
    configure_logging(get_settings().log_level)
    log.info("fba_worker_starting")
    setup_jobs()

    def _shutdown(signum: int, frame: object) -> None:
        log.info("fba_worker_shutdown_requested")
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    log.info("fba_worker_running", job_count=len(scheduler.get_jobs()))
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
