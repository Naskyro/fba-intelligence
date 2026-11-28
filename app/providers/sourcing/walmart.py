"""Walmart price lookup — Playwright headless + fallback estimate.

Two modes:
  1. Live scrape: Playwright headless Chrome, extracts real Walmart prices.
  2. Estimated: source_price = buy_box_price * ESTIMATE_RATIO (paper-trade fallback).

For the paper-trading experiment the estimated mode is intentionally conservative
so we don't over-count profitability.  Real prices replace estimates once a live
scrape succeeds.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

log = logging.getLogger(__name__)

ESTIMATE_RATIO = 0.65   # assume Walmart is 65% of Amazon BB when scrape fails
_cache: dict[str, tuple["WalmartResult", datetime]] = {}
_TTL  = timedelta(hours=4)


@dataclass
class WalmartResult:
    query:      str
    name:       str
    price:      Optional[float]
    url:        str
    in_stock:   bool
    scraped_at: datetime
    is_estimate: bool = False
    item_id:    Optional[str] = None


def _scrape(query: str) -> Optional[WalmartResult]:
    """Try a real Playwright scrape. Returns None on any failure."""
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        return None

    now = datetime.now(timezone.utc)
    search_url = f"https://www.walmart.com/search?q={query.replace(' ', '+')}"

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
            )
            ctx = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                locale="en-US",
                viewport={"width": 1280, "height": 800},
            )
            page = ctx.new_page()
            page.goto(search_url, wait_until="domcontentloaded", timeout=25_000)

            # Give JS a moment to render prices
            try:
                page.wait_for_selector("span[data-automation-id], [itemprop='price'], span.w_iUH7",
                                       timeout=8_000)
            except PWTimeout:
                pass

            items = page.evaluate("""
                () => {
                    const results = [];
                    const links = [...document.querySelectorAll('a[href*="/ip/"]')]
                        .filter(a => a.closest('[data-item-id]') || a.closest('[data-automation-id]'));
                    for (const link of links.slice(0, 10)) {
                        const card = link.closest('[data-item-id]') ||
                                     link.closest('[data-automation-id]') ||
                                     link.parentElement;
                        if (!card) continue;
                        // Price: look for dollar amount spans
                        let price = null;
                        for (const el of card.querySelectorAll('span, div')) {
                            const t = el.textContent.trim();
                            if (/^\$\d+\.\d{2}$/.test(t) && el.children.length === 0) {
                                price = parseFloat(t.slice(1));
                                break;
                            }
                        }
                        const nameEl = card.querySelector('[itemprop="name"] span, .w_iUH7, [data-automation-id="product-title"] span');
                        const name   = nameEl ? nameEl.textContent.trim() : link.textContent.trim();
                        const href   = link.getAttribute('href') || '';
                        const idM    = href.match(/\\/ip\\/[^\\/]+\\/(\\d+)/);
                        const outEl  = card.querySelector('[data-automation-id="out-of-stock-text"]');
                        if (price && price > 0) {
                            results.push({name, price, url: 'https://www.walmart.com'+href,
                                          itemId: idM ? idM[1] : '', inStock: !outEl});
                        }
                    }
                    return results;
                }
            """)
            browser.close()

        if items:
            best = min(
                (i for i in items if i.get("inStock", True)),
                key=lambda x: x["price"],
                default=min(items, key=lambda x: x["price"]),
            )
            return WalmartResult(
                query=query, name=best["name"][:80], price=best["price"],
                url=best["url"], in_stock=best.get("inStock", True),
                scraped_at=now, is_estimate=False, item_id=best.get("itemId"),
            )

    except Exception as exc:
        log.warning("Walmart scrape failed for %r: %s", query[:40], exc)
    return None


def search_walmart(query: str, bb_price: Optional[float] = None) -> Optional[WalmartResult]:
    """Public API. Returns WalmartResult (live or estimated) or None."""
    now = datetime.now(timezone.utc)
    cached, exp = _cache.get(query, (None, now))
    if cached and now < exp:
        return cached

    result = _scrape(query)

    # Fallback: estimate from BB price
    if result is None and bb_price and bb_price > 0:
        est_price = round(bb_price * ESTIMATE_RATIO, 2)
        result = WalmartResult(
            query=query, name=f"[ESTIMATED] {query[:50]}", price=est_price,
            url=f"https://www.walmart.com/search?q={query.replace(' ', '+')}",
            in_stock=True, scraped_at=now, is_estimate=True,
        )
        log.info("Walmart estimate for %r: $%.2f (%.0f%% of BB $%.2f)",
                 query[:40], est_price, ESTIMATE_RATIO * 100, bb_price)

    if result:
        _cache[query] = (result, now + _TTL)
    return result
