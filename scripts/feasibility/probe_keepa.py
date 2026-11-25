"""Offline and live Keepa feasibility probe.

Usage
-----
Offline (zero tokens, default):
    python scripts/feasibility/probe_keepa.py --dry-run

Live (requires credentials and explicit budget approval):
    python scripts/feasibility/probe_keepa.py --live --budget 25 --asins B00EXAMPLE1,B00EXAMPLE2

The script validates the token budget, makes the minimum required requests,
records cost and latency, and writes a partial feasibility report.
Live mode is blocked unless KEEPA_LIVE_MODE=true AND KEEPA_API_KEY is set.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import click

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


@click.command()
@click.option("--dry-run", is_flag=True, default=True, help="Run offline validation only (default).")
@click.option("--live", is_flag=True, default=False, help="Enable live API calls (requires credentials and budget).")
@click.option("--budget", type=int, default=0, help="Token budget for this run. Required for --live.")
@click.option("--asins", type=str, default="", help="Comma-separated ASINs to probe (live mode).")
@click.option("--output", type=click.Path(), default=None, help="Output JSON report path.")
def main(dry_run: bool, live: bool, budget: int, asins: str, output: Optional[str]) -> None:
    """Keepa feasibility probe â€” offline and live modes."""
    from app.config.settings import get_settings
    from app.providers.keepa.parser import keepa_time_to_utc, parse_history_array, parse_product
    from app.providers.keepa.token_accounting import BudgetLedger

    settings = get_settings()
    report: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "live" if live else "dry_run",
        "token_budget": budget,
        "findings": {},
        "blockers": [],
        "warnings": [],
    }

    click.echo("=" * 60)
    click.echo("FBA Intelligence â€” Keepa Feasibility Probe")
    click.echo("=" * 60)

    # â”€â”€ Offline checks â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    click.echo("\n[OFFLINE] Validating parser and timestamp conversion...")

    from tests.fixtures.keepa.synthetic_products import (
        SYNTHETIC_STANDARD_PRODUCT,
        SYNTHETIC_NO_MONTHLY_SOLD,
        SYNTHETIC_OOS_PERIODS,
    )

    p1 = parse_product(SYNTHETIC_STANDARD_PRODUCT)
    p2 = parse_product(SYNTHETIC_NO_MONTHLY_SOLD)
    p3 = parse_product(SYNTHETIC_OOS_PERIODS)

    report["findings"]["offline_parser"] = {
        "synthetic_products_parsed": 3,
        "product_types": [p1.product_type, p2.product_type, p3.product_type],
        "monthly_sold_missing_rate": sum([
            1 if p.monthly_sold_is_missing else 0
            for p in [p1, p2, p3]
        ]) / 3,
        "oos_periods_detected": sum(1 for pt in p3.price_amazon_history if pt.is_missing),
    }
    click.echo("  âœ“ Parser: 3 synthetic products parsed successfully")
    click.echo(f"  âœ“ Monthly-sold missing rate in fixtures: "
               f"{report['findings']['offline_parser']['monthly_sold_missing_rate']:.0%}")
    click.echo(f"  âœ“ OOS periods detected: {report['findings']['offline_parser']['oos_periods_detected']}")

    # Timestamp check
    from app.providers.keepa.parser import KEEPA_EPOCH_OFFSET
    kt = 870_112
    dt = keepa_time_to_utc(kt)
    report["findings"]["timestamp_conversion"] = {
        "keepa_epoch_offset": KEEPA_EPOCH_OFFSET,
        "example_keepa_time": kt,
        "example_utc": dt.isoformat(),
        "formula": "(keepa_time + 21_564_000) * 60 = Unix_seconds_UTC",
    }
    click.echo(f"  âœ“ Timestamp conversion: {kt} â†’ {dt.isoformat()}")

    # â”€â”€ Live check â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    if not live:
        report["blockers"].append({
            "reason": "live_mode_not_requested",
            "message": "Run with --live --budget N to enable live API probing.",
            "action": "Provide KEEPA_API_KEY, set KEEPA_LIVE_MODE=true, and approve a token budget.",
        })
        click.echo("\n[BLOCKED] Live API probe not requested.")
        click.echo("  To run live: python probe_keepa.py --live --budget 25 --asins ASIN1,ASIN2")
        _write_report(report, output)
        return

    if not settings.keepa_has_credentials:
        report["blockers"].append({
            "reason": "no_api_key",
            "message": "KEEPA_API_KEY is not set.",
        })
        click.echo("\n[BLOCKED] KEEPA_API_KEY is not configured. Cannot proceed with live probe.")
        _write_report(report, output)
        sys.exit(1)

    if not settings.keepa_live_mode:
        report["blockers"].append({
            "reason": "live_mode_disabled",
            "message": "KEEPA_LIVE_MODE is false. Set to true to enable live requests.",
        })
        click.echo("\n[BLOCKED] KEEPA_LIVE_MODE is false.")
        _write_report(report, output)
        sys.exit(1)

    if budget <= 0:
        report["blockers"].append({
            "reason": "no_budget",
            "message": "Token budget is 0 or not specified. Use --budget N.",
        })
        click.echo("\n[BLOCKED] No token budget specified. Use --budget 25.")
        _write_report(report, output)
        sys.exit(1)

    asin_list = [a.strip() for a in asins.split(",") if a.strip()]
    if not asin_list:
        click.echo("\n[INFO] No ASINs specified. Use --asins ASIN1,ASIN2 for product probing.")
        asin_list = []

    # Live probe
    from app.providers.keepa.client import KeepaClient
    from app.providers.keepa.rate_limiter import KeepaRateLimiter

    ledger = BudgetLedger(total_budget=budget)
    rate_limiter = KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)

    click.echo(f"\n[LIVE] Budget: {budget} tokens. ASINs: {asin_list or 'none'}")
    live_results = []

    with KeepaClient(ledger=ledger, rate_limiter=rate_limiter) as client:
        for asin in asin_list[:5]:  # max 5 in a probe
            click.echo(f"  Requesting {asin}...")
            try:
                data = client.get_products([asin], history=False)
                products = data.get("products", [])
                if products:
                    parsed = parse_product(products[0])
                    live_results.append({
                        "asin": asin,
                        "product_type": parsed.product_type,
                        "has_title": parsed.title is not None,
                        "monthly_sold_missing": parsed.monthly_sold_is_missing,
                        "has_fba_fee": parsed.fba_pick_pack_fee_cents is not None,
                        "tokens_consumed": data.get("tokensConsumed"),
                        "tokens_left": data.get("tokensLeft"),
                    })
                    click.echo(f"    âœ“ {asin}: type={parsed.product_type}, title={'yes' if parsed.title else 'no'}")
            except Exception as exc:
                live_results.append({"asin": asin, "error": str(exc)})
                click.echo(f"    âœ— {asin}: {exc}")

    report["findings"]["live_probe"] = {
        "asins_requested": len(asin_list),
        "results": live_results,
        "ledger_summary": ledger.summary(),
    }

    _write_report(report, output)
    click.echo(f"\n[DONE] Tokens used: {ledger.confirmed_consumed}/{budget}")


def _write_report(report: dict, output: Optional[str]) -> None:
    if output:
        Path(output).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        click.echo(f"\nReport written to: {output}")
    else:
        click.echo("\n[REPORT SUMMARY]")
        click.echo(f"  Blockers: {len(report.get('blockers', []))}")
        click.echo(f"  Findings: {list(report.get('findings', {}).keys())}")


if __name__ == "__main__":
    main()

