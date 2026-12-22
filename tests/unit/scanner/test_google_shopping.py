"""SerpApi Google Shopping parsing and matching (no network)."""
from app.providers.sourcing import google_shopping as gs


class _Resp:
    def __init__(self, data): self._d = data
    def json(self): return self._d


def test_find_offers_filters_and_sorts(monkeypatch):
    data = {"shopping_results": [
        {"source": "Walmart", "extracted_price": 9.97, "title": "Equate Vitamin D3 Gummies 100 Count", "product_link": "w", "delivery": "Free delivery"},
        {"source": "eBay", "extracted_price": 5.00, "title": "Equate Vitamin D3 Gummies 100 Count"},
        {"source": "Target", "extracted_price": 8.49, "title": "Equate Vitamin D3 Gummies 60 Count"},
        {"source": "CVS", "extracted_price": 11.0, "title": "Used Equate Vitamin D3 Gummies 100 Count"},
        {"source": "Walgreens", "extracted_price": 7.99, "title": "Equate Vitamin D3 Gummies, 100 ct"},
    ]}
    monkeypatch.setattr(gs.httpx, "get", lambda *a, **k: _Resp(data))
    r = gs.find_offers("k", "q", "Equate Vitamin D3 Gummies 100 Count", "Equate")
    assert [o["store"] for o in r["offers"]] == ["Walgreens", "Walmart"]   # eBay, wrong size, used removed
    assert r["offers"][1]["free_shipping"] is True


def test_error_passthrough(monkeypatch):
    monkeypatch.setattr(gs.httpx, "get", lambda *a, **k: _Resp({"error": "Invalid API key"}))
    assert gs.find_offers("k", "q", "t", "b")["error"] == "Invalid API key"


def test_max_price_sent_as_integer(monkeypatch):
    seen = {}
    def fake_get(url, params=None, timeout=None):
        seen.update(params); return _Resp({"shopping_results": []})
    monkeypatch.setattr(gs.httpx, "get", fake_get)
    gs.find_offers("k", "q", "t", "b", max_price=7.43)
    assert seen["max_price"] == 8 and isinstance(seen["max_price"], int)
    gs.deals("k", "q", max_price=35.0)
    assert seen["max_price"] == 35 and isinstance(seen["max_price"], int)
