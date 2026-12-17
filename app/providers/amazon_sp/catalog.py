"""Catalog Items API (2022-04-01): brand, pack size and UPC for up to 20 ASINs per call.

Costs no Keepa tokens. Rate limit 2 req/s. Used to drop multi-packs/bundles and to
learn which brands are gated for this account before any Keepa spend.
"""
from __future__ import annotations

import time
from urllib.parse import quote_plus

import httpx

from app.providers.amazon_sp.eligibility import SP_API_HOST, _access_token

BATCH = 20


def catalog_lookup(settings, asins: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(asins), BATCH):
        chunk = asins[i:i + BATCH]
        params = {
            "identifiers": ",".join(chunk), "identifiersType": "ASIN",
            "marketplaceIds": settings.sp_api_marketplace_id,
            "includedData": "summaries,identifiers", "pageSize": BATCH,
        }
        data = None
        for attempt in range(3):
            try:
                resp = httpx.get(f"{SP_API_HOST}/catalog/2022-04-01/items", params=params, timeout=30,
                                 headers={"x-amz-access-token": _access_token(settings)})
                if resp.status_code == 429:
                    time.sleep(2 * (attempt + 1))
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except Exception as exc:
                for a in chunk:
                    out[a] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
                break
        for item in (data or {}).get("items") or []:
            asin = item.get("asin")
            summ = next(iter(item.get("summaries") or []), {})
            upcs = [x.get("identifier") for grp in item.get("identifiers") or []
                    for x in grp.get("identifiers") or [] if x.get("identifierType") in ("UPC", "EAN", "GTIN")]
            out[asin] = {
                "brand": summ.get("brand") or "",
                "title": summ.get("itemName") or "",
                "model": summ.get("modelNumber") or summ.get("partNumber") or "",
                "package_quantity": summ.get("packageQuantity"),
                "upc": upcs[0] if upcs else "",
            }
        time.sleep(0.55)
    return out


def store_links(brand: str, title: str, model: str = "", upc: str = "") -> dict[str, str]:
    """Search links for the stores where retail arbitrage inventory actually comes from.

    Searching by UPC or model number finds the exact item; brand + short title is the fallback.
    These are search pages only — in-store price and stock still need checking.
    """
    words = " ".join((title or "").replace(",", " ").split()[:8])
    q = upc or (f"{brand} {model}".strip() if model else f"{brand} {words}".strip())
    e = quote_plus(q)
    return {
        "Walmart": f"https://www.walmart.com/search?q={e}",
        "Target": f"https://www.target.com/s?searchTerm={e}",
        "Home Depot": f"https://www.homedepot.com/s/{e}",
        "Lowe's": f"https://www.lowes.com/search?searchTerm={e}",
        "Walgreens": f"https://www.walgreens.com/search/results.jsp?Ntt={e}",
        "Google Shopping": f"https://www.google.com/search?tbm=shop&q={e}",
    }
