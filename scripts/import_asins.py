"""Check a list of ASINs (e.g. a public "auto-ungate" spreadsheet) against YOUR account.

Eligible ASINs -> their brands are recorded as open; gated ASINs with an approval link -> the
Ungate Queue (tagged "auto-ungate list", sorted first). SP-API calls are free; no Keepa tokens.

Usage:
  python scripts/import_asins.py path/to/list.xlsx|csv|txt
  python scripts/import_asins.py            # process the list uploaded on the Ungate Queue page
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402
from app.core.persist import load_json, save_json  # noqa: E402
from app.providers.amazon_sp.catalog import catalog_lookup  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402

PENDING = ls.REPO / "digests" / "pending_asins.json"
ASIN_RE = re.compile(r"\b(B0[A-Z0-9]{8})\b")


def extract_asins(data: bytes, name: str = "") -> list[str]:
    """ASINs from .xlsx (zipped XML), .csv or .txt bytes, in order, de-duplicated."""
    text = ""
    if name.lower().endswith(".xlsx") or data[:2] == b"PK":
        with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
            text = " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    else:
        text = data.decode("utf-8-sig", "ignore")
    return list(dict.fromkeys(ASIN_RE.findall(text.upper())))


def run(asins: list[str], source: str = "auto-ungate list", show_list: bool = False) -> dict:
    print(f"\nChecking {len(asins)} ASINs against your account (free, ~2/sec)")
    elig = ls._eligibility_map(asins)
    catalog = catalog_lookup(ls.settings, asins)
    ls._record_brand_stats(catalog, elig)
    stats = ls._load_brand_stats()
    outcome = Counter()
    for a in asins:
        e = elig.get(a)
        b = (catalog.get(a) or {}).get("brand")
        if not e:
            outcome["unknown"] += 1
            continue
        has_link = any("Request approval: " in r for r in e.reasons or [])
        kind = ("eligible" if e.status == EligibilityStatus.ELIGIBLE
                else "apply" if has_link else "closed" if e.status == EligibilityStatus.NOT_ELIGIBLE else "unknown")
        outcome[kind] += 1
        if b and b in stats and kind in ("eligible", "apply"):
            stats[b]["source"] = source
    save_json(ls.BRAND_STATS, stats)
    brands = {(catalog.get(a) or {}).get("brand") for a in asins} - {None, ""}
    open_b = sorted(b for b in brands if stats.get(b, {}).get("eligible") and not stats[b].get("gated"))
    apply_b = sorted(b for b in brands if stats.get(b, {}).get("approval_url") and stats[b].get("gated"))
    if show_list:
        print("\nELIGIBLE FOR YOU (ASIN | title):")
        for a in asins:
            if elig.get(a) and elig[a].status == EligibilityStatus.ELIGIBLE:
                print(f"  {a} | {((catalog.get(a) or {}).get('title') or '')[:70]}")
    print(f"[done] eligible {outcome['eligible']} | can apply {outcome['apply']} | closed {outcome['closed']}"
          f" | unknown {outcome['unknown']}")
    print(f"  {len(open_b)} brands fully open, {len(apply_b)} brands to apply for -> Ungate Queue page")
    if open_b:
        print("  open: " + ", ".join(open_b[:40]))
    return {"outcome": dict(outcome), "open": open_b, "apply": apply_b}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?")
    ap.add_argument("--limit", type=int, default=3000)
    ap.add_argument("--list", action="store_true", help="print every eligible ASIN")
    a = ap.parse_args()
    if a.path:
        p = Path(a.path)
        asins = extract_asins(p.read_bytes(), p.name)
    else:
        asins = load_json(PENDING, [])
        if not asins:
            sys.exit("No file given and nothing uploaded on the Ungate Queue page.")
    run(asins[:a.limit], show_list=a.list)
    if not a.path:
        save_json(PENDING, [])
