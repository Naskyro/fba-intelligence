"""Analyze latest scan candidates and print ranked deal table."""
from __future__ import annotations
import json, sys
from pathlib import Path
from decimal import Decimal

REPO    = Path(__file__).resolve().parents[1]
DIGESTS = REPO / "digests"

def _latest():
    files = sorted(DIGESTS.glob("scan_*.json"), reverse=True)
    return files[0] if files else None

REFERRAL = Decimal("0.15")
FBA_BY_OZ = [(4,3.06),(8,3.15),(12,3.61),(16,4.35),(20,5.10),(48,6.75)]

def fba_fee(oz: float) -> Decimal:
    for limit, fee in FBA_BY_OZ:
        if oz <= limit:
            return Decimal(str(fee))
    return Decimal("9.73")

f = _latest()
if not f:
    print("No scan file. Run: python scripts/live_scan.py --budget 400")
    sys.exit(1)

data   = json.load(open(f))
scored = data.get("all_scored") or []
cands  = [r for r in scored if r.get("decision") in ("CANDIDATE","BUY")]
cands.sort(key=lambda r: -(float(r.get("max_cogs") or 0)/float(r.get("P") or 1)))

print(f"\nScan: {f.name}  |  {len(scored)} scored  |  {len(cands)} candidates\n")
print(f"{'#':<3} {'ASIN':<12} {'BB$':>6} {'max$':>6} {'head':>5} {'30d':>5} "
      f"{'FBA':>4} {'fees':>6} {'payout':>7} {'amz':>4}  Title")
print("-"*100)

for i, r in enumerate(cands, 1):
    P      = float(r.get("P") or 0)
    mc     = float(r.get("max_cogs") or 0)
    m30    = float(r.get("my_30d") or 0)
    wt     = float(r.get("weight_oz") or 16)
    nfba   = r.get("count_new") or 0
    amz    = "YES" if r.get("amazon_on_listing") else "no"
    head   = mc/P if P else 0
    ref    = P * 0.15
    fba    = float(fba_fee(wt))
    fees   = ref + fba
    payout = P - fees
    title  = (r.get("title") or "")[:35].encode("ascii","replace").decode()
    print(f"{i:<3} {r['asin']:<12} {P:>6.2f} {mc:>6.2f} {head:>4.0%} {m30:>5.0f} "
          f"{nfba:>4} {fees:>6.2f} {payout:>7.2f} {amz:>4}  {title}")

print()
print("SKIP list (gated for new accounts):")
skip = ["B0GS3Z1X2Q","B0DHY92HBL","B0DHY8DC6R","B0CQKLDWY8","B0CQKL4YTB","B0H9T4JBF7"]
for asin in skip:
    r = next((r for r in cands if r.get("asin")==asin), None)
    if r:
        t = (r.get("title") or "")[:45].encode("ascii","replace").decode()
        print(f"  {asin}  {t}")

print()
print("REAL RA targets (ungated, check Seller Amp):")
real = [r for r in cands if r.get("asin") not in skip]
for r in real:
    t = (r.get("title") or "")[:55].encode("ascii","replace").decode()
    print(f"  {r['asin']}  ${float(r.get('P') or 0):.2f} BB  max_cogs=${float(r.get('max_cogs') or 0):.2f}  {t}")
