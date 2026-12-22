"""Catalog Items API (2022-04-01): brand, pack size and UPC for up to 20 ASINs per call.

Costs no Keepa tokens. Rate limit 2 req/s. Used to drop multi-packs/bundles and to
learn which brands are gated for this account before any Keepa spend.
"""
from __future__ import annotations

import time
from urllib.parse import quote, quote_plus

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


_STOP = {"for", "with", "and", "the", "of", "in", "to", "a", "an", "by", "pack", "count", "ct", "-", "|", "&"}


def _short_query(brand: str, title: str, n: int = 6) -> str:
    """Brand + first few meaningful title words — what store search boxes match best."""
    words = []
    for w in (title or "").replace(",", " ").replace("(", " ").replace(")", " ").split():
        lw = w.lower().strip(".:;")
        if lw in _STOP or lw == (brand or "").lower():
            continue
        words.append(w.strip(".:;"))
        if len(words) >= n:
            break
    return " ".join([brand] + words).strip() if brand else " ".join(words)


def store_links(brand: str, title: str, model: str = "", upc: str = "") -> dict[str, str]:
    """Search links for finding the item to buy.

    Store sites (Walmart/Target/etc.) don't search well by UPC, so they get brand + short
    title. Google Shopping compares prices across stores at once and is listed first;
    the UPC search on Google finds exact-match listings anywhere. These are searches,
    not confirmed prices — in-store/online price and stock must still be checked.
    """
    q = _short_query(brand, title)
    e, sp = quote_plus(q), quote(q)
    links = {
        "Google Shopping (all stores)": f"https://www.google.com/search?tbm=shop&q={e}",
        "Walmart": f"https://www.walmart.com/search?q={e}",
        "Target": f"https://www.target.com/s?searchTerm={e}",
        "Home Depot": f"https://www.homedepot.com/s/{sp}",
        "Lowe's": f"https://www.lowes.com/search?searchTerm={e}",
        "Walgreens": f"https://www.walgreens.com/search/results.jsp?Ntt={e}",
        "CVS": f"https://www.cvs.com/search?searchTerm={e}",
    }
    if upc:
        links["Google (exact UPC)"] = f"https://www.google.com/search?q={quote_plus(upc)}"
    return links


def search_catalog(settings, keywords: str, brand: str = "", page_size: int = 5) -> list[dict]:
    """Keyword search of Amazon's catalog (2022-04-01 searchCatalogItems). Free; 2 req/s."""
    params = {"keywords": keywords[:200], "marketplaceIds": settings.sp_api_marketplace_id,
              "includedData": "summaries,identifiers", "pageSize": page_size}
    if brand:
        params["brandNames"] = brand
    for attempt in range(3):
        try:
            resp = httpx.get(f"{SP_API_HOST}/catalog/2022-04-01/items", params=params, timeout=30,
                             headers={"x-amz-access-token": _access_token(settings)})
            if resp.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            resp.raise_for_status()
            break
        except Exception:
            return []
    else:
        return []
    out = []
    for item in resp.json().get("items") or []:
        summ = next(iter(item.get("summaries") or []), {})
        out.append({"asin": item.get("asin"), "brand": summ.get("brand") or "",
                    "title": summ.get("itemName") or "", "package_quantity": summ.get("packageQuantity")})
    time.sleep(0.55)
    return out
