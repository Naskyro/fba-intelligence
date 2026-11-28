"""Daily digest writer — writes a file-based summary each morning.

Output: C:\\FBA Tool\\digests\\YYYY-MM-DD.txt
  - Top 10 CANDIDATE/BUY picks sorted by max_cogs headroom and my_30d
  - Yesterday's graded outcomes summary
  - Any job failures from pt_runs
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DIGEST_DIR = Path(__file__).resolve().parents[3] / "digests"


def write_digest(
    candidates: list[dict],
    outcomes_summary: Optional[str] = None,
    job_errors: Optional[list[dict]] = None,
    as_of: Optional[date] = None,
    output_dir: Optional[Path] = None,
) -> Path:
    """Write the daily digest file and return its path.

    Parameters
    ----------
    candidates : list[dict]
        Today's CANDIDATE/BUY predictions, each a dict with keys:
        asin, decision, max_cogs, my_30d, P, suggested_qty, reasons
    outcomes_summary : str, optional
        Pre-formatted scoreboard summary string.
    job_errors : list[dict], optional
        Failed runs from pt_runs.
    as_of : date, optional
        Date for the digest (defaults to today UTC).
    output_dir : Path, optional
        Override the default digests/ directory.
    """
    today = as_of or datetime.now(timezone.utc).date()
    out_dir = output_dir or DIGEST_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{today}.txt"

    lines = [
        f"FBA Intelligence — Daily Digest",
        f"Date: {today}  (UTC)",
        f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "=" * 60,
        "",
    ]

    # Top 10 candidates
    lines.append(f"TOP CANDIDATES ({min(len(candidates), 10)} shown)")
    lines.append("-" * 60)
    if candidates:
        # Sort by headroom = max_cogs/P desc, then my_30d desc
        def _sort_key(c: dict):
            mc = float(c.get("max_cogs") or 0)
            p = float(c.get("P") or 1)
            m30 = float(c.get("my_30d") or 0)
            return (-(mc / p if p > 0 else 0), -m30)

        for i, c in enumerate(sorted(candidates, key=_sort_key)[:10], start=1):
            mc = c.get("max_cogs")
            p = c.get("P")
            m30 = c.get("my_30d")
            headroom = f"{float(mc)/float(p):.0%}" if mc and p else "n/a"
            lines.append(
                f"  {i:>2}. {c['asin']}  [{c['decision']}]  "
                f"max_cogs=${mc:.2f}  headroom={headroom}  "
                f"my_30d={m30:.1f}  qty={c.get('suggested_qty', '?')}"
                if mc and m30 else
                f"  {i:>2}. {c['asin']}  [{c['decision']}]  max_cogs={mc}  my_30d={m30}"
            )
    else:
        lines.append("  (no candidates today)")

    lines.append("")

    # Outcomes / scoreboard
    lines.append("GRADED OUTCOMES")
    lines.append("-" * 60)
    if outcomes_summary:
        lines.extend(["  " + ln for ln in outcomes_summary.splitlines()])
    else:
        lines.append("  (no outcomes to report)")
    lines.append("")

    # Job errors
    lines.append("JOB HEALTH")
    lines.append("-" * 60)
    if job_errors:
        for err in job_errors:
            lines.append(f"  FAILED: {err.get('job')}  error={err.get('error')}")
    else:
        lines.append("  All jobs completed successfully.")
    lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Digest written to %s", path)
    return path
