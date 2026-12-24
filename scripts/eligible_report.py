"""Everything you can sell: every ASIN the app knows about, checked against YOUR account.

Sources: data/asin_targets.csv (profit targets), data/auto_ungate_list.csv, and every ASIN in the
eligibility cache (past scans, mining, TA imports). Eligibility uses SP-API (free, cached 7 days).

Outputs (also shown on the Ungate Queue page):
  digests/eligible_asins.csv  — asin, brand, title, max_buy (if known), source
  keyword list for TA / store reverse searches (brand + short product name)

Usage: python scripts/eligible_report.py [--limit 4000]
"""
from __future__ import annotations

import argparse
import csv
import io
import logging
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402
from scripts.import_asins import extract_asins  # noqa: E402
from app.core.persist import load_json, save_json  # noqa: E402
from app.providers.amazon_sp.catalog import _short_query, catalog_lookup  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402

REPORT = ls.REPO / "digests" / "eligible_report.json"
DATA = ls.REPO / "data"


def _targets() -> dict[str, float]:
    p = DATA / "asin_targets.csv"
    if not p.exists():
        return {}
    out = {}
    for row in csv.DictReader(io.StringIO(p.read_text(encoding="utf-8"))):
        try:
            out[row["asin"]] = float(row["max_buy"])
        except (KeyError, ValueError):
            pass
    return out


def collect() -> dict[str, str]:
    """ASIN -> source label, in priority order."""
    src: dict[str, str] = {}
    for a in _targets():
        src.setdefault(a, "profit targets")
    p = DATA / "auto_ungate_list.csv"
    if p.exists():
        for a in extract_asins(p.read_bytes(), p.name):
            src.setdefault(a, "auto-ungate list")
    for a in load_json(ls.ELIG_CACHE, {}):
        if isinstance(a, str) and len(a) == 10:
            src.setdefault(a, "past scans")
    return src


def build(elig: dict, catalog: dict, src: dict[str, str], max_buy: dict[str, float]) -> dict:
    rows = []
    for a, e in elig.items():
        if e.status != EligibilityStatus.ELIGIBLE:
            continue
        c = catalog.get(a) or {}
        rows.append({"asin": a, "brand": c.get("brand") or "", "title": (c.get("title") or "")[:120],
                     "max_buy": max_buy.get(a, ""), "source": src.get(a, "")})
    rows.sort(key=lambda r: (r["max_buy"] == "", r["brand"].lower(), r["title"]))
    by_brand = Counter(r["brand"] for r in rows if r["brand"])
    keywords, seen = [], set()
    for r in rows:                                   # one short product query per eligible ASIN
        q = _short_query(r["brand"], r["title"], n=4)
        if q and q.lower() not in seen:
            seen.add(q.lower())
            keywords.append(q)
    return {"ts": time.time(), "checked": len(elig), "eligible": rows,
            "brands": by_brand.most_common(), "keywords": keywords,
            "gated": sum(e.status == EligibilityStatus.NOT_ELIGIBLE for e in elig.values())}


def run(limit: int = 4000) -> dict:
    src = collect()
    asins = list(src)[:limit]
    print(f"\nChecking {len(asins)} ASINs against your account "
          f"({sum(v == 'profit targets' for v in src.values())} profit targets, "
          f"{sum(v == 'auto-ungate list' for v in src.values())} auto-ungate list, "
          f"{sum(v == 'past scans' for v in src.values())} from past scans). Cached ones are instant.")
    elig = ls._eligibility_map(asins)
    ok = [a for a in asins if elig[a].status == EligibilityStatus.ELIGIBLE]
    catalog = catalog_lookup(ls.settings, ok) if ok else {}
    ls._record_brand_stats(catalog, {a: elig[a] for a in ok})
    rep = build(elig, catalog, src, _targets())
    save_json(REPORT, rep)
    out = ls.REPO / "digests" / "eligible_asins.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["asin", "brand", "title", "max_buy", "source"])
        w.writeheader()
        w.writerows(rep["eligible"])
    print(f"\nELIGIBLE: {len(rep['eligible'])} of {rep['checked']} | gated: {rep['gated']}")
    by_src = defaultdict(int)
    for r in rep["eligible"]:
        by_src[r["source"]] += 1
    print("  by source: " + ", ".join(f"{k} {v}" for k, v in by_src.items()))
    print("\nTop brands you can sell: " + ", ".join(f"{b} ({n})" for b, n in rep["brands"][:30]))
    print("\nPROFIT TARGETS YOU CAN SELL (asin | max buy | title):")
    for r in rep["eligible"]:
        if r["max_buy"] != "":
            print(f"  {r['asin']} | ${r['max_buy']:>6} | {r['title'][:70]}")
    print(f"\nREVERSE-SEARCH KEYWORDS ({len(rep['keywords'])}) — also on the Ungate Queue page:")
    for k in rep["keywords"]:
        print(f"  {k}")
    print(f"\nSaved: {out.name} + eligible_report (dashboard)")
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=4000)
    run(ap.parse_args().limit)
