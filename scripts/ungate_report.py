"""Print what you can try to ungate, grouped: T-code (Transparency) / apply / open / closed-or-waiting.

Usage: python scripts/ungate_report.py
"""
from __future__ import annotations

import logging
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

from scripts import live_scan as ls  # noqa: E402


def groups(stats: dict) -> dict[str, list[tuple[str, dict]]]:
    out = {"tcode": [], "apply": [], "open": [], "partly": [], "done": []}
    for b, v in stats.items():
        status = v.get("ungate_status")
        if status == "tcode" or (v.get("tcode") and status not in ("approved", "denied", "invoice")):
            out["tcode"].append((b, v))
        elif status in ("approved",) or (v.get("eligible") and not v.get("gated")):
            out["open"].append((b, v))
        elif status in ("invoice", "denied"):
            out["done"].append((b, v))
        elif v.get("approval_url") and v.get("gated"):
            out["partly" if v.get("eligible") else "apply"].append((b, v))
    rank = lambda kv: (kv[1].get("source") != "auto-ungate list", -len(kv[1].get("small_sellers") or []), -kv[1].get("gated", 0))
    return {k: sorted(v, key=rank) for k, v in out.items()}


def _url(v: dict) -> str:
    u = v.get("approval_url") or ""
    return u + ("&" if "?" in u else "?") + "itemcondition=new" if u and "itemcondition" not in u else u


if __name__ == "__main__":
    stats = ls._load_brand_stats()
    g = groups(stats)
    print(f"\n=== T-CODE (Transparency) — {len(g['tcode'])} brands ===")
    print("Sellable only if every unit has the 'T' 2D barcode / SN serial code on the box. Check a unit first.")
    for b, v in g["tcode"]:
        print(f"  {b:<30} {_url(v)}")
    print(f"\n=== TRY TO UNGATE (click Apply) — {len(g['apply'])} brands ===")
    for b, v in g["apply"]:
        tag = "* " if v.get("source") == "auto-ungate list" else "  "
        print(f"{tag}{b:<30} small sellers {len(v.get('small_sellers') or []):>2} | {_url(v)}")
    print(f"\n=== PARTLY OPEN (some products eligible; apply for the rest) — {len(g['partly'])} ===")
    for b, v in g["partly"]:
        print(f"  {b:<30} {v['eligible']}/{v['eligible'] + v['gated']} open | {_url(v)}")
    print(f"\n=== OPEN (every checked product eligible) — {len(g['open'])} ===")
    print("  " + ", ".join(b for b, _ in g["open"]))
    print(f"\n({len(g['done'])} marked Needs invoice / Denied are hidden)")
    msgs = Counter(v.get("reason") for v in stats.values() if v.get("reason"))
    if msgs:
        print("\nWhat Amazon says when gated (most common):")
        for m, n in msgs.most_common(8):
            print(f"  {n:>4}x  {m}")
