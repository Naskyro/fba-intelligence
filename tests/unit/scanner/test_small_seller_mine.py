from types import SimpleNamespace

from scripts import small_seller_mine as m
from app.providers.amazon_sp.eligibility import EligibilityStatus


class FakeClient:
    seller_search_works = True

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def find_products(self, selection):
        if "sellerIds" in selection:
            if not self.seller_search_works:
                raise RuntimeError("400")
            return {"asinList": ["B000000001", "B000000002"]}
        return {"asinList": ["S00000001A"]}
    def _request(self, path, params, estimated_cost=0):
        if path == "product" and "offers" in params:
            return {"products": [{"asin": "S00000001A", "liveOffersOrder": [0, 1],
                                  "offers": [{"sellerId": "NEW1"}, {"sellerId": "BIG1"}]}]}
        if path == "seller" and params.get("storefront"):
            return {"sellers": {params["seller"]: {"sellerName": "New Seller", "currentRatingCount": 7,
                                                   "asinList": ["B000000001", "B000000002"]}}}
        if path == "seller":
            return {"sellers": {"NEW1": {"currentRatingCount": 7}, "BIG1": {"currentRatingCount": 5000}}}
        return {"products": [{"asin": a} for a in params["asin"].split(",")]}


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "STOREFRONTS", tmp_path / "fronts.json")
    monkeypatch.setattr(m, "SMALL_IDS", tmp_path / "ids.json")
    monkeypatch.setattr(m, "SNOWBALL", tmp_path / "snow.json")
    monkeypatch.setattr(m.ls, "ELIG_CACHE", tmp_path / "elig.json")
    monkeypatch.setattr(m.ls, "REPO", tmp_path)
    monkeypatch.setattr(m.ls, "BRAND_STATS", tmp_path / "b.json")
    monkeypatch.setattr(m, "KeepaClient", FakeClient)
    monkeypatch.setattr(m.ls, "_get_with_retry", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    monkeypatch.setattr(m.ls, "_verify_product", lambda p, slug: {
        "asin": p["asin"], "decision": "CANDIDATE", "P": "19.99", "max_cogs": "8.00", "title": "Game", "reasons": []})
    monkeypatch.setattr(m.ls, "_check_live_offers", lambda c, cands, l: None)
    monkeypatch.setattr(m.ls, "_apply_live_amazon", lambda cands: None)
    monkeypatch.setattr(m.S, "serpapi_key", "", raising=False)
    monkeypatch.setattr(m, "catalog_lookup", lambda st, asins: {"B000000001": {"brand": "OpenCo"},
                                                                "B000000002": {"brand": "LockedCo"}})

    def elig(asins):
        out = {}
        for a in asins:
            ok = a == "B000000001"
            out[a] = SimpleNamespace(status=EligibilityStatus.ELIGIBLE if ok else EligibilityStatus.NOT_ELIGIBLE,
                                     reasons=[] if ok else ["Restricted | Request approval: https://sc/approve?asin=" + a])
        return out
    monkeypatch.setattr(m.ls, "_eligibility_map", elig)


def test_mining_seller_id_search(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    out = m.run(budget=2000, max_ratings=100, n_storefronts=5, seeds_per_cat=1, max_check=50)
    assert [c["asin"] for c in out] == ["B000000001"]
    csvs = list((tmp_path / "digests").glob("ta_reverse_*.csv"))
    assert csvs and "B000000001" in csvs[0].read_text()
    stats = m.ls._load_brand_stats()
    assert stats["OpenCo"]["eligible"] == 1 and stats["LockedCo"]["approval_url"].endswith("B000000002")


def test_mining_storefront_fallback(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(FakeClient, "seller_search_works", False)
    out = m.run(budget=2000, max_ratings=100, n_storefronts=5, seeds_per_cat=1, max_check=50)
    assert [c["asin"] for c in out] == ["B000000001"] and out[0]["small_sellers"] == 1
    assert m.ls._load_brand_stats()["LockedCo"]["small_sellers"] == ["NEW1"]


def test_snowball_saved_and_reused(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    m.run(budget=2000, max_ratings=100, n_storefronts=5, seeds_per_cat=1, max_check=50)
    assert m.load_json(m.SNOWBALL, []) == ["B000000001"]
    seen = []
    orig = m._live_sellers
    monkeypatch.setattr(m, "_live_sellers", lambda c, asins: seen.extend(asins) or orig(c, asins))
    m.run(budget=2000, max_ratings=100, n_storefronts=5, seeds_per_cat=1, max_check=50, skip_seeds=True)
    assert seen[:1] == ["B000000001"]
