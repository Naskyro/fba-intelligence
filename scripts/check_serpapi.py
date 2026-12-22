"""Verify the SerpApi key and show what Google Shopping returns for one product.

Usage: python scripts/check_serpapi.py ["search words"]   (uses 1 SerpApi search)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config.settings import get_settings
from app.providers.sourcing.google_shopping import find_offers

s = get_settings()
print("SERPAPI_KEY:", f"set ({len(s.serpapi_key)} chars)" if s.serpapi_key else "MISSING")
if not s.serpapi_key:
    sys.exit("Add SERPAPI_KEY in Railway -> Variables.")
q = sys.argv[1] if len(sys.argv) > 1 else "OXO Good Grips Garlic Press"
res = find_offers(s.serpapi_key, q, q, q.split()[0])
print("error:", res["error"])
for o in res["offers"]:
    print(f"  ${o['price']:>7.2f}  {o['store']:<20} free_ship={o['free_shipping']}  {o['title'][:60]}")
