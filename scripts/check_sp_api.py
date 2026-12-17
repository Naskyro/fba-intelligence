"""Verify SP-API credentials and show eligibility for a few ASINs.

Usage:  python scripts/check_sp_api.py [ASIN ...]
Never prints secret values.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.settings import get_settings
from app.providers.amazon_sp.eligibility import check_eligibility

s = get_settings()
for name in ("sp_api_lwa_app_id", "sp_api_lwa_client_secret", "sp_api_refresh_token", "sp_api_seller_id"):
    v = getattr(s, name)
    print(f"{name.upper():<26} {'set (' + str(len(v)) + ' chars)' if v else 'MISSING'}")
print(f"{'SP_API_MARKETPLACE_ID':<26} {s.sp_api_marketplace_id}")
if not s.sp_api_configured:
    sys.exit("\nSP-API not configured — add the missing variables in Railway.")

asins = sys.argv[1:] or ["B07XVMST72", "B0FQJH54TR", "B0DR9Q42SF"]  # Expo cleaner, DJI mic, Stanley tumbler
print()
for a in asins:
    r = check_eligibility(a, s.sp_api_marketplace_id)
    print(f"{a}  {r.status.value}")
    for reason in r.reasons:
        print(f"    {reason}")

print("\nLive Buy Box (Pricing API):")
from app.providers.amazon_sp.market import fee_estimates, live_offers
offers = live_offers(s, asins)
for a in asins:
    print(f"{a}  {offers.get(a)}")

prices = {a: o["bb_price"] for a, o in offers.items() if not o.get("error") and o.get("bb_price")}
if prices:
    print("\nExact FBA fees (Fees API):")
    for a, f in fee_estimates(s, prices).items():
        print(f"{a}  at ${prices[a]}: {f}")

print("\nCatalog (brand / pack size / UPC):")
from app.providers.amazon_sp.catalog import catalog_lookup
for a, c in catalog_lookup(s, asins).items():
    print(f"{a}  {c}")
