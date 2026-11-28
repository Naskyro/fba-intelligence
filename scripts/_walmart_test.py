"""Try Walmart's internal JSON API endpoints."""
import httpx, json

sess = httpx.Client(
    headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.walmart.com/",
    },
    follow_redirects=True, timeout=20,
)

# Walmart's internal search API
url = "https://www.walmart.com/search/api/preso?query=owala+freesip+24oz&cat_id=0&prg=desktop"
r = sess.get(url)
print(f"preso API: {r.status_code} {r.headers.get('content-type','')[:40]}")
if r.status_code == 200 and "json" in r.headers.get("content-type",""):
    d = r.json()
    items = d.get("items", [])
    print(f"  Items: {len(items)}")
    for it in items[:3]:
        print(f"  ${it.get('primaryOffer',{}).get('offerPrice')}  {it.get('title','')[:50]}")

# Try the newer API
url2 = "https://www.walmart.com/search?q=owala+freesip+24oz&typeahead=owala&affinityOverride=default"
r2 = sess.get(url2, headers={"Accept": "application/json, text/plain, */*", "x-requested-with": "fetch"})
print(f"\nnewer API: {r2.status_code} {r2.headers.get('content-type','')[:40]}")
if "json" in r2.headers.get("content-type",""):
    d2 = r2.json()
    print("keys:", list(d2.keys())[:8])
