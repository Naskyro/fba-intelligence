"""Seller Amp batch launcher.

Reads the latest scan results and opens each candidate in a browser tab,
pre-filled with ASIN, sell price, and (optionally) your source cost.

Usage:
    # Open all candidates from the last scan, no source cost
    python scripts/launch_sas.py

    # Open candidates with a source cost pre-filled (you override per-item in SAS)
    python scripts/launch_sas.py --cost 12.99

    # Set your Seller Amp integration token once; it persists in .env
    python scripts/launch_sas.py --set-token YOUR_TOKEN_HERE

    # Open specific ASINs
    python scripts/launch_sas.py --asins B0FJ6VZPCM,B0HB9ZH3WG --cost 14.00

Options:
    --scan FILE   Path to a scan JSON (default: latest in digests/)
    --cost PRICE  Source cost to pre-fill in Seller Amp
    --max N       Maximum tabs to open (default: 10)
    --asins LIST  Comma-separated ASINs to override scan file
    --set-token T Save integration token to .env
    --dry-run     Print URLs without opening them
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import webbrowser
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.providers.seller_amp.links import build_sas_url

DIGESTS_DIR = REPO / "digests"
ENV_FILE    = REPO / ".env"


def _latest_scan() -> Path | None:
    files = sorted(DIGESTS_DIR.glob("scan_*.json"), reverse=True)
    return files[0] if files else None


def _load_candidates(scan_path: Path) -> list[dict]:
    with open(scan_path, encoding="utf-8") as f:
        data = json.load(f)
    candidates = [r for r in (data.get("candidates") or [])
                  if r.get("decision") in ("CANDIDATE", "BUY")]
    return candidates


def _get_token() -> str | None:
    """Read SELLER_AMP_INTEGRATION_TOKEN from .env."""
    if not ENV_FILE.exists():
        return None
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("SELLER_AMP_INTEGRATION_TOKEN="):
            val = line.split("=", 1)[1].strip()
            return val if val else None
    return None


def _set_token(token: str) -> None:
    """Write integration token to .env."""
    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
    if "SELLER_AMP_INTEGRATION_TOKEN=" in text:
        lines = []
        for line in text.splitlines():
            if line.startswith("SELLER_AMP_INTEGRATION_TOKEN="):
                lines.append(f"SELLER_AMP_INTEGRATION_TOKEN={token}")
            else:
                lines.append(line)
        ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        ENV_FILE.write_text(text + f"\nSELLER_AMP_INTEGRATION_TOKEN={token}\n", encoding="utf-8")
    print(f"Token saved to .env")


def _print_summary(candidates: list[dict]) -> None:
    print(f"\n{'='*65}")
    print(f"  CANDIDATES — {len(candidates)} items ready for Seller Amp")
    print(f"{'='*65}")
    for i, r in enumerate(candidates, 1):
        mc = r.get("max_cogs"); p = r.get("P")
        headroom = f"{float(mc)/float(p):.0%}" if mc and p else "n/a"
        title = (r.get("title") or "").encode("ascii", "replace").decode("ascii")[:45]
        amz = " [AMAZON ON LISTING]" if r.get("amazon_on_listing") else ""
        print(f"  #{i:>2}  {r['asin']}{amz}")
        print(f"       {title}")
        print(f"       BB=${float(p):.2f}  max_cogs=${float(mc):.2f}  headroom={headroom}" if mc and p else "")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Open Seller Amp for every candidate")
    parser.add_argument("--scan",      type=str,   default=None,  help="Scan JSON path")
    parser.add_argument("--cost",      type=float, default=None,  help="Source cost to pre-fill")
    parser.add_argument("--max",       type=int,   default=10,    help="Max tabs to open")
    parser.add_argument("--asins",     type=str,   default=None,  help="Comma-separated ASINs")
    parser.add_argument("--set-token", type=str,   default=None,  help="Save SAS integration token")
    parser.add_argument("--dry-run",   action="store_true",       help="Print URLs, don't open")
    args = parser.parse_args()

    if args.set_token:
        _set_token(args.set_token)
        return

    token = _get_token()

    # Resolve candidates
    if args.asins:
        asins = [a.strip() for a in args.asins.split(",") if a.strip()]
        candidates = [{"asin": a, "P": None, "max_cogs": None,
                       "decision": "MANUAL", "title": "", "amazon_on_listing": False}
                      for a in asins]
    else:
        scan_path = Path(args.scan) if args.scan else _latest_scan()
        if not scan_path or not scan_path.exists():
            print("No scan file found. Run  python scripts/live_scan.py  first.")
            sys.exit(1)
        candidates = _load_candidates(scan_path)
        print(f"Loaded {len(candidates)} candidates from: {scan_path.name}")

    if not candidates:
        print("No candidates to launch.")
        sys.exit(0)

    _print_summary(candidates[:args.max])

    source_cost = Decimal(str(args.cost)) if args.cost else None

    # Confirm before opening tabs
    total = min(len(candidates), args.max)
    if not args.dry_run:
        print(f"About to open {total} Seller Amp tab(s) in your browser.")
        if token:
            print(f"Integration token: configured")
        else:
            print("No integration token set. Use --set-token TOKEN to configure.")
        print("Press Enter to continue, Ctrl+C to cancel...")
        try:
            input()
        except KeyboardInterrupt:
            print("\nCancelled.")
            return

    opened = 0
    for r in candidates[:total]:
        asin  = r["asin"]
        sell  = Decimal(str(r["P"])) if r.get("P") else None
        url   = build_sas_url(
            asin=asin,
            source_cost=source_cost,
            sell_price=sell,
            integration_token=token,
        )

        title_safe = (r.get("title") or "").encode("ascii","replace").decode("ascii")[:50]
        print(f"  {asin}  {title_safe}")
        print(f"  {url}")

        if not args.dry_run:
            webbrowser.open(url)
            opened += 1
            if opened < total:
                time.sleep(0.8)   # slight delay so Chrome doesn't block pop-ups

    if not args.dry_run:
        print(f"\nOpened {opened} tabs. Check your browser.")
        print("\nIn Seller Amp:")
        print("  1. Enter your source cost (what you found it for at Walmart/Target)")
        print("  2. Check eligibility (green = you can sell it)")
        print("  3. Verify Buy Box competition and FBA fees")
        print("  4. If it looks good, note the ASIN and source price")
    else:
        print(f"\n[DRY RUN] Would have opened {total} tabs.")


if __name__ == "__main__":
    main()
