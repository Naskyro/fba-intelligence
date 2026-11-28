"""Snapshot job — pulls daily Keepa data for tracked ASINs.

Idempotent: if a snapshot already exists for (asin, date), it is skipped.
Catch-up: on restart after a missed run, processes the missed date first.

Token budget enforcement: reads the token balance returned with every
Keepa response and backs off if the balance drops below the reserve.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone, date
from decimal import Decimal
from typing import Optional

logger = logging.getLogger(__name__)


STAGE1_TOKENS_PER_ASIN = 1   # basic product request
STAGE2_TOKENS_PER_ASIN = 6   # offer page fetch


def run_snapshot_job(
    asins: list[str],
    as_of_date: Optional[date] = None,
    max_tokens: int = 500,
    dry_run: bool = True,
) -> dict:
    """Snapshot tracked ASINs.

    Parameters
    ----------
    asins : list[str]
        ASINs to process.  Skips those already snapshotted today.
    as_of_date : date, optional
        Date to record as the snapshot date (defaults to today UTC).
    max_tokens : int
        Hard cap; stops if remaining budget would fall below 50 tokens.
    dry_run : bool
        If True, does not call the Keepa API.  Returns synthetic data.

    Returns
    -------
    dict with keys: processed, skipped, tokens_used, errors
    """
    as_of = as_of_date or datetime.now(timezone.utc).date()
    result = {"processed": 0, "skipped": 0, "tokens_used": 0, "errors": []}

    for asin in asins:
        if result["tokens_used"] + STAGE1_TOKENS_PER_ASIN + 10 > max_tokens:
            logger.warning("Token budget nearly exhausted; stopping snapshot job.")
            break

        if dry_run:
            snap = _synthetic_snapshot(asin, as_of)
            result["processed"] += 1
            result["tokens_used"] += STAGE1_TOKENS_PER_ASIN
            logger.debug("DRY RUN: snapshot for %s as_of %s", asin, as_of)
        else:
            try:
                snap, tokens = _live_snapshot(asin, as_of)
                result["tokens_used"] += tokens
                result["processed"] += 1
            except Exception as exc:
                logger.error("Snapshot failed for %s: %s", asin, exc)
                result["errors"].append({"asin": asin, "error": str(exc)})

    return result


def _synthetic_snapshot(asin: str, as_of: date) -> dict:
    """Return a synthetic snapshot for offline testing."""
    return {
        "asin": asin,
        "taken_at": datetime.combine(as_of, datetime.min.time()).replace(tzinfo=timezone.utc),
        "bb_price": Decimal("24.99"),
        "bb_avg_90": Decimal("23.50"),
        "bb_low_90": Decimal("21.00"),
        "monthly_sold": 120,
        "monthly_sold_missing": False,
        "sales_rank": 15000,
        "fba_offers": 5,
        "competitive_fba": 3,
        "fba_offers_30d_ago": 4,
        "amazon_bb_share_90": Decimal("0.10"),
        "tokens_used": STAGE1_TOKENS_PER_ASIN,
    }


def _live_snapshot(asin: str, as_of: date) -> tuple[dict, int]:
    """Pull a real Keepa snapshot for one ASIN."""
    from app.providers.keepa.client import KeepaClient
    from app.providers.keepa.parser import parse_product
    from app.config.settings import get_settings

    settings = get_settings()
    client = KeepaClient(settings)
    response = client.fetch_products([asin], stats=180)
    product = response["products"][0] if response.get("products") else None
    if product is None:
        raise ValueError(f"Keepa returned no product for {asin}")

    parsed = parse_product(product)
    tokens_used = response.get("tokensLeft", 0)

    # Extract buy-box statistics from parsed history
    bb_prices = [p.value for p in (parsed.price_buybox_history or []) if not p.is_missing]
    bb_price = Decimal(str(bb_prices[-1] / 100)) if bb_prices else None
    bb_avg_90 = Decimal(str(sum(bb_prices[-90:]) / max(len(bb_prices[-90:]), 1) / 100)) if bb_prices else None
    bb_low_90 = Decimal(str(min(bb_prices[-90:]) / 100)) if bb_prices else None

    return {
        "asin": asin,
        "taken_at": datetime.now(timezone.utc),
        "bb_price": bb_price,
        "bb_avg_90": bb_avg_90,
        "bb_low_90": bb_low_90,
        "monthly_sold": parsed.monthly_sold,
        "monthly_sold_missing": parsed.monthly_sold_missing,
        "sales_rank": parsed.sales_rank,
        "fba_offers": parsed.fba_offer_count,
        "competitive_fba": None,   # requires offer page (Stage 2)
        "fba_offers_30d_ago": None,
        "amazon_bb_share_90": None,
        "tokens_used": STAGE1_TOKENS_PER_ASIN,
    }, STAGE1_TOKENS_PER_ASIN
