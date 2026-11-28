"""Scan Walmart rollback/clearance pages and return products with UPCs.

Workflow (corrected RA direction):
  Walmart sale/clearance → get UPC → Keepa ASIN lookup → Amazon price/rank
  → score deal → paper-trade buy if ROI >= 30%

Uses a single Playwright browser session for efficiency.
"""
from __future__ import annotations
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)

CLEARANCE_URLS = [
    # Walmart rollback/clearance landing pages by ungated category
    "https://www.walmart.com/shop/deals/sports-outdoors",
    "https://www.walmart.com/shop/deals/home",
    "https://www.walmart.com/shop/deals/office",
    "https://www.walmart.com/shop/deals/tools",
]

@dataclass
class WalmartProduct:
    name:        str
    price:       float
    was_price:   Optional[float]
    savings_pct: Optional[float]
    url:         str
    item_id:     Optional[str]
    upc:         Optional[str]
    scraped_at:  datetime


def scrape_clearance(max_per_page: int = 30, headless: bool = True) -> list[WalmartProduct]:
    """Return up to max_per_page sale products per URL."""
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    except ImportError:
        log.error("playwright not installed")
        return []

    results: list[WalmartProduct] = []
    now = datetime.now(timezone.utc)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=headless,
            args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
        )
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            viewport={"width": 1280, "height": 900},
        )

        for url in CLEARANCE_URLS:
            page = ctx.new_page()
            try:
                log.info("Scraping: %s", url)
                page.goto(url, wait_until="domcontentloaded", timeout=25_000)
                try:
                    page.wait_for_selector("a[href*='/ip/']", timeout=8_000)
                except PWTimeout:
                    pass

                items = page.evaluate("""
                    (maxItems) => {
                        const results = [];
                        const links = [...document.querySelectorAll('a[href*="/ip/"]')]
                            .filter(a => {
                                const card = a.closest('[data-item-id]') ||
                                             a.closest('[data-automation-id]') ||
                                             a.closest('section');
                                return card !== null;
                            });

                        const seen = new Set();
                        for (const link of links) {
                            if (results.length >= maxItems) break;
                            const href = link.getAttribute('href') || '';
                            const idM  = href.match(/\\/ip\\/[^\\/]+\\/(\\d+)/);
                            if (!idM) continue;
                            const itemId = idM[1];
                            if (seen.has(itemId)) continue;
                            seen.add(itemId);

                            const card = link.closest('[data-item-id]') ||
                                         link.closest('[data-automation-id]') ||
                                         link.closest('section') ||
                                         link.parentElement;

                            // Name
                            const nameEl = card ? card.querySelector(
                                '[itemprop="name"] span, [data-automation-id="product-title"] span, .w_iUH7'
                            ) : null;
                            const name = nameEl ? nameEl.textContent.trim()
                                                : link.textContent.trim();

                            // Current price
                            let price = null;
                            const priceEls = card ? [...card.querySelectorAll('span, div')] : [];
                            for (const el of priceEls) {
                                const t = el.textContent.trim();
                                if (/^\\$\\d+\\.\\d{2}$/.test(t) && el.children.length === 0) {
                                    price = parseFloat(t.slice(1));
                                    break;
                                }
                            }

                            // Was price (original / strikethrough)
                            let wasPrice = null;
                            const wasEls = card ? card.querySelectorAll(
                                '[data-automation-id="was-price"] span, .strike, s span, del span'
                            ) : [];
                            for (const el of wasEls) {
                                const t = el.textContent.trim();
                                if (/^\\$\\d+\\.\\d{2}$/.test(t)) {
                                    wasPrice = parseFloat(t.slice(1));
                                    break;
                                }
                            }

                            const savings = (price && wasPrice && wasPrice > price)
                                ? Math.round((1 - price / wasPrice) * 100) : null;

                            if (price && price >= 10 && price <= 100) {
                                results.push({
                                    name: name.trim().substring(0, 100),
                                    price, wasPrice, savings,
                                    url: 'https://www.walmart.com' + href,
                                    itemId,
                                });
                            }
                        }
                        return results;
                    }
                """, max_per_page)

                for it in (items or []):
                    results.append(WalmartProduct(
                        name=it.get("name", ""),
                        price=it["price"],
                        was_price=it.get("wasPrice"),
                        savings_pct=it.get("savings"),
                        url=it.get("url", url),
                        item_id=it.get("itemId"),
                        upc=None,
                        scraped_at=now,
                    ))
                log.info("  %s → %d items", url.split("/")[-1], len(items or []))

            except Exception as exc:
                log.warning("Error scraping %s: %s", url, exc)
            finally:
                page.close()

        browser.close()

    log.info("Total Walmart clearance items: %d", len(results))
    return results
