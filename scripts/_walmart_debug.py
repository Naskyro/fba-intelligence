"""Debug Walmart page structure to find right selectors."""
from playwright.sync_api import sync_playwright
import re, json

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    ctx = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        locale="en-US",
    )
    page = ctx.new_page()
    page.goto("https://www.walmart.com/search?q=owala+freesip+24oz", wait_until="networkidle", timeout=30000)

    # Save HTML snippet for analysis
    html = page.content()
    # Find price patterns
    prices = re.findall(r'\$\s*(\d+\.\d{2})', html)
    print("Dollar prices found:", prices[:10])

    # Look for JSON data blobs with product info
    # Walmart inlines product data in a script called __WML_REDUX_INITIAL_STATE__
    m = re.search(r'__WML_REDUX_INITIAL_STATE__\s*=\s*(\{.{200,}?\});?\s*</script>', html, re.DOTALL)
    if m:
        print("Found WML state, length:", len(m.group(1)))
        try:
            state = json.loads(m.group(1))
            items = state.get("tempo",{}).get("moduleState",{})
            print("state keys:", list(state.keys())[:10])
        except: pass

    # Try evaluate to get text of price elements
    price_texts = page.evaluate("""
        () => {
            const all = [...document.querySelectorAll('[data-automation-id]')];
            return all.filter(el => el.dataset.automationId && el.dataset.automationId.includes('price'))
                      .map(el => ({id: el.dataset.automationId, text: el.textContent.trim().substring(0,80)}))
                      .slice(0, 10);
        }
    """)
    print("automation-id price elements:", price_texts)

    # Get all visible prices with context
    visible = page.evaluate("""
        () => {
            const spans = [...document.querySelectorAll('span')].filter(el => {
                const t = el.textContent.trim();
                return /^\$\d+\.\d{2}$/.test(t) && el.offsetParent !== null;
            });
            return spans.map(s => {
                const card = s.closest('[data-item-id]') || s.closest('section');
                const name = card ? (card.querySelector('[itemprop="name"]') || card.querySelector('a span'))?.textContent?.trim() : '';
                return {price: s.textContent.trim(), name: (name || '').substring(0, 60), 
                        link: card ? (card.querySelector('a[href*="/ip/"]')?.href || '') : ''};
            }).slice(0, 8);
        }
    """)
    print("Visible prices:", json.dumps(visible, indent=2))

    browser.close()
