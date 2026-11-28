"""Debug Walmart with stealth mode — screenshot + price extraction."""
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth

stealth = Stealth()

with sync_playwright() as pw:
    browser = pw.chromium.launch(
        headless=True,
        args=["--no-sandbox","--disable-gpu","--disable-blink-features=AutomationControlled"],
    )
    ctx = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        viewport={"width":1280,"height":900},
        locale="en-US",
    )
    page = ctx.new_page()
    stealth.apply_stealth_sync(page)

    url = "https://www.walmart.com/shop/deals/sports-outdoors"
    print(f"Loading: {url}")
    page.goto(url, wait_until="domcontentloaded", timeout=35000)
    page.wait_for_timeout(5000)

    page.screenshot(path="C:/FBA Tool/digests/walmart_stealth.png", full_page=False)
    print("Title:", page.title())

    links = page.evaluate("""
        () => [...document.querySelectorAll('a[href*="/ip/"]')].slice(0,5).map(a => ({
            href: a.href.substring(0,80), text: a.textContent.trim().substring(0,50)
        }))
    """)
    print(f"IP links: {len(links)}")
    for l in links:
        print(f"  {l['href']}  |  {l['text']}")

    # Try to find prices
    prices = page.evaluate("""
        () => {
            const spans = [...document.querySelectorAll('span, div')];
            return spans
                .filter(el => /^\$\d+\.\d{2}$/.test(el.textContent.trim()) && el.children.length===0)
                .slice(0,8)
                .map(el => el.textContent.trim());
        }
    """)
    print(f"Dollar prices: {prices}")

    browser.close()
