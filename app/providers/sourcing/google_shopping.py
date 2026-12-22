"""Real store prices via SerpApi's Google Shopping engine.

Docs: https://serpapi.com/google-shopping-api  (engine=google_shopping, results in
`shopping_results[]` with `source`, `extracted_price`, `title`, `product_link`, `delivery`).

One search = one SerpApi credit (cached repeats within 1h are free). Results are online
prices only; tax is added by the caller, shipping is only known when `delivery` says free.
"""
from __future__ import annotations

import math
import re

import httpx

SERPAPI_URL = "https://serpapi.com/search.json"

# Marketplaces / resellers whose listings aren't retail-source inventory
_EXCLUDED_SOURCES = ("amazon", "ebay", "walmart - seller", "mercari", "poshmark", "etsy", "aliexpress",
                     "temu", "wish", "whatnot", "facebook", "offerup", "back market")
_USED_RE = re.compile(r"\b(used|refurbished|renewed|pre-owned|open box|for parts)\b", re.I)
_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(oz|fl oz|ml|l|lb|lbs|g|kg|count|ct|pack|pk|inch|in|ft|qt|gal)\b", re.I)


def _sizes(title: str) -> set[str]:
    return {f"{float(n):g}{u.lower().replace('lbs', 'lb').replace('ct', 'count').replace('pk', 'pack')}"
            for n, u in _SIZE_RE.findall(title or "")}


def _matches(amazon_title: str, brand: str, offer_title: str) -> bool:
    """Same brand, and every size/count on the Amazon listing appears in the offer."""
    t = (offer_title or "").lower()
    if brand and brand.lower() not in t:
        return False
    need = _sizes(amazon_title)
    return not need or need <= _sizes(offer_title)


def find_offers(api_key: str, query: str, amazon_title: str, brand: str,
                max_price: float | None = None, timeout: float = 30) -> dict:
    params = {"engine": "google_shopping", "q": query, "gl": "us", "hl": "en",
              "sort_by": 1, "api_key": api_key}
    if max_price:
        params["max_price"] = max(1, math.ceil(max_price))   # SerpApi requires a positive integer
    try:
        resp = httpx.get(SERPAPI_URL, params=params, timeout=timeout)
        data = resp.json()
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"[:200], "offers": []}
    if data.get("error"):
        return {"error": str(data["error"])[:200], "offers": []}

    offers = []
    for r in data.get("shopping_results") or []:
        src = (r.get("source") or "").strip()
        price = r.get("extracted_price")
        title = r.get("title") or ""
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        if any(x in src.lower() for x in _EXCLUDED_SOURCES) or _USED_RE.search(title) or r.get("second_hand_condition"):
            continue
        if not _matches(amazon_title, brand, title):
            continue
        offers.append({
            "store": src, "price": float(price), "title": title[:120],
            "link": r.get("product_link") or r.get("link") or "",
            "free_shipping": "free" in (r.get("delivery") or "").lower(),
            "delivery": r.get("delivery") or "",
        })
    offers.sort(key=lambda o: o["price"])
    return {"error": None, "offers": offers[:5]}


def deals(api_key: str, query: str, max_price: float = 40.0, on_sale: bool = True,
          timeout: float = 30) -> dict:
    """Store deals for a brand/keyword (reverse sourcing): retail sources only, cheapest first."""
    params = {"engine": "google_shopping", "q": query, "gl": "us", "hl": "en", "sort_by": 1,
              "max_price": max(1, math.ceil(max_price)), "api_key": api_key}
    if on_sale:
        params["on_sale"] = "true"
    try:
        data = httpx.get(SERPAPI_URL, params=params, timeout=timeout).json()
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"[:200], "offers": []}
    if data.get("error"):
        return {"error": str(data["error"])[:200], "offers": []}
    out = []
    for r in data.get("shopping_results") or []:
        src, price, title = (r.get("source") or "").strip(), r.get("extracted_price"), r.get("title") or ""
        if not isinstance(price, (int, float)) or price < 3:
            continue
        if any(x in src.lower() for x in _EXCLUDED_SOURCES) or _USED_RE.search(title) or r.get("second_hand_condition"):
            continue
        out.append({"store": src, "price": float(price), "title": title[:150],
                    "link": r.get("product_link") or r.get("link") or "",
                    "free_shipping": "free" in (r.get("delivery") or "").lower(),
                    "old_price": r.get("extracted_old_price")})
    return {"error": None, "offers": out}
