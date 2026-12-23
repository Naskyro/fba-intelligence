"""Category ungate sweep: which Amazon categories are open, gated (can apply) or hard-restricted for YOUR account.

For each category: top-selling arbitrage-friendly listings (Keepa Product Finder, ~11 tokens) -> Amazon
eligibility for your account (SP-API, free). If most listings across several brands are gated with an
approval link, the category itself is likely gated -> shows on the Ungate Queue page with an Apply link.

Usage: python scripts/category_sweep.py [--per-cat 10]
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402
from app.core.persist import load_json, save_json  # noqa: E402
from app.providers.amazon_sp.catalog import catalog_lookup  # noqa: E402
from app.providers.amazon_sp.eligibility import EligibilityStatus  # noqa: E402
from app.providers.keepa.client import KeepaClient  # noqa: E402
from app.providers.keepa.rate_limiter import KeepaRateLimiter  # noqa: E402
from app.providers.keepa.token_accounting import BudgetLedger  # noqa: E402

S = ls.settings
CATEGORY_GATES = ls.REPO / "digests" / "category_gates.json"
EXTRA_CATEGORIES = {
    "Beauty & Personal Care": 3760911, "Grocery & Gourmet Food": 16310101, "Video Games": 468642,
    "Electronics": 172282, "Clothing, Shoes & Jewelry": 7141123011, "Collectibles & Fine Art": 4991425011,
    "Cell Phones & Accessories": 2335752011, "Appliances": 2619525011,
}


def _selection(cat_id: int) -> dict:
    return {"categories_include": [cat_id], "current_SALES_gte": 1, "current_SALES_lte": 100_000,
            "buyBoxIsAmazon": False, "current_COUNT_NEW_gte": 3, "current_BUY_BOX_SHIPPING_gte": 500,
            "sort": [["current_SALES", "asc"]], "page": 0, "perPage": 50}


def _link(reasons: list[str]) -> str:
    return next((r.split("Request approval: ")[1] for r in reasons or [] if "Request approval: " in r), "")


def classify(rows: list[dict]) -> str:
    """rows: [{"brand", "status": eligible|gated|hard}] -> open | gated | hard | mixed."""
    if not rows:
        return "unknown"
    n = len(rows)
    elig = sum(r["status"] == "eligible" for r in rows)
    gated = [r for r in rows if r["status"] == "gated"]
    hard = sum(r["status"] == "hard" for r in rows)
    if elig / n >= 0.5:
        return "open"
    if len(gated) / n >= 0.6 and len({r["brand"] for r in gated}) >= 3:
        return "gated"
    if hard / n >= 0.6:
        return "hard"
    return "mixed"


def run(per_cat: int) -> dict:
    cats = {**ls.CATEGORIES, **EXTRA_CATEGORIES}
    ledger = BudgetLedger(total_budget=len(cats) * 15 + 50)
    prev = load_json(CATEGORY_GATES, {})
    picks: dict[str, list[str]] = {}
    print(f"\nCategory sweep — {len(cats)} categories x {per_cat} listings")
    with KeepaClient(ledger=ledger, rate_limiter=KeepaRateLimiter(plan_rate=S.keepa_plan_rate)) as client:
        for name, cid in cats.items():
            try:
                fr = ls._get_with_retry(client.find_products, selection=_selection(cid))
                picks[name] = (fr.get("asinList") or [])[:per_cat * 2]
                time.sleep(3)
            except Exception as exc:
                print(f"  {name}: skipped ({exc})")
    all_asins = list(dict.fromkeys(a for v in picks.values() for a in v))
    catalog = catalog_lookup(S, all_asins) if all_asins else {}
    elig = ls._eligibility_map(all_asins) if all_asins else {}
    ls._record_brand_stats(catalog, elig)

    out = {}
    for name, asins in picks.items():
        rows, seen_brands = [], set()
        for a in asins:                       # one listing per brand, so a single gated brand can't skew it
            b = (catalog.get(a) or {}).get("brand") or a
            if b in seen_brands or a not in elig:
                continue
            seen_brands.add(b)
            e = elig[a]
            link = _link(e.reasons)
            status = ("eligible" if e.status == EligibilityStatus.ELIGIBLE
                      else "gated" if link else "hard" if e.status == EligibilityStatus.NOT_ELIGIBLE else "unknown")
            rows.append({"asin": a, "brand": b, "status": status, "link": link,
                         "reason": (e.reasons or [""])[0].split(" | ")[0][:160]})
            if len(rows) >= per_cat:
                break
        verdict = classify(rows)
        gated = [r for r in rows if r["status"] == "gated"]
        out[name] = {**{k: v for k, v in prev.get(name, {}).items() if k in ("ungate_status", "ungate_ts")},
                     "verdict": verdict, "checked": len(rows),
                     "eligible": sum(r["status"] == "eligible" for r in rows), "gated": len(gated),
                     "hard": sum(r["status"] == "hard" for r in rows),
                     "approval_url": gated[0]["link"] if gated else "", "sample_asin": gated[0]["asin"] if gated else "",
                     "reason": gated[0]["reason"] if gated else "", "rows": rows, "ts": time.time()}
        print(f"  {name:<28} {verdict:<7} open {out[name]['eligible']}/{len(rows)} | gated {len(gated)} | "
              f"hard {out[name]['hard']}")
    save_json(CATEGORY_GATES, out)
    g = [n for n, v in out.items() if v["verdict"] == "gated"]
    print(f"\n{len(g)} categories you can apply for: {', '.join(g) or '-'} — see the Ungate Queue page.")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-cat", type=int, default=10)
    run(ap.parse_args().per_cat)
