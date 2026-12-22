"""Import a Tactical Arbitrage CSV export and confirm each lead with this app's rules.

TA supplies the store price + Amazon match; this app then checks Amazon eligibility for
your account, Keepa rules (Buy Box, rotation, IP risk, hazmat, PL), live Amazon Buy Box
and exact fees, and keeps only leads where store price + tax <= max buy.

Usage: python scripts/import_ta.py path/to/tacticalarbitrage_XXXX.csv [--keepa-budget 400]
Writes digests/scan_<ts>_ta.json (shown on the Candidates page as confirmed listings).
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.reverse_source import confirm  # noqa: E402


def _money(v: str) -> float | None:
    try:
        return float((v or "").replace("$", "").replace(",", "").strip())
    except ValueError:
        return None


def parse_ta_csv(text: str) -> tuple[dict, dict]:
    """Return ({asin: {"deal": ..., "catalog": ...}}, skip_counts). Cheapest in-stock store per ASIN."""
    matched: dict[str, dict] = {}
    skipped = {"no_asin_or_price": 0, "out_of_stock": 0, "pack_mismatch": 0, "low_match_quality": 0}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        asin = (row.get("Sell: Product ID") or "").strip()
        price = _money(row.get("Buy: Price"))
        if len(asin) != 10 or not price or price <= 0:
            skipped["no_asin_or_price"] += 1
            continue
        if (row.get("Buy: In Stock") or "").strip().lower() == "no":
            skipped["out_of_stock"] += 1
            continue
        buy_pack = (row.get("Buy: Pack QTY") or "1").strip() or "1"
        sell_pack = (row.get("Sell: Pack Quantity") or buy_pack).strip() or buy_pack
        if buy_pack != sell_pack:
            skipped["pack_mismatch"] += 1
            continue
        try:
            if float(row.get("Match Quality") or 100) < 80:
                skipped["low_match_quality"] += 1
                continue
        except ValueError:
            pass
        deal = {"store": (row.get("Buy: From") or "").strip(), "price": price,
                "title": (row.get("Buy: Title") or "")[:150], "link": (row.get("Buy: URL") or "").strip(),
                "free_shipping": False, "query_brand": (row.get("Sell: Brand") or "").strip(),
                "ta_gross_profit": row.get("Gross Profit"), "ta_roi": row.get("Gross ROI")}
        prev = matched.get(asin)
        if not prev or price < prev["deal"]["price"]:
            matched[asin] = {"deal": deal, "catalog": {"asin": asin, "title": row.get("Sell: Title") or "",
                                                        "brand": deal["query_brand"]}}
    return matched, skipped


def run(text: str, keepa_budget: int = 400) -> list[dict]:
    matched, skipped = parse_ta_csv(text)
    print(f"\nTA import — {len(matched)} leads with a store price | skipped: "
          + ", ".join(f"{k} {v}" for k, v in skipped.items() if v))
    if not matched:
        print("[5] CONFIRMED: 0 (no usable rows — turn on 'Only find profitable' and 'Hide out of stock' in TA)")
        return []
    return confirm(matched, keepa_budget, "ta")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--keepa-budget", type=int, default=400)
    a = ap.parse_args()
    run(Path(a.csv).read_text(encoding="utf-8-sig", errors="replace"), a.keepa_budget)
