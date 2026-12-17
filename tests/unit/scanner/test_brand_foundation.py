"""Brand-foundation discovery + listing-age / flat-price rules (no network)."""
from types import SimpleNamespace

from app.providers.amazon_sp.eligibility import EligibilityResult, EligibilityStatus as S
from tests.unit.scanner.test_live_scan_verify import _prod, ls


def test_new_listing_rejected():
    p = _prod()
    p["listedSince"] = int(((ls.datetime.now(ls.timezone.utc) - ls.datetime(2011, 1, 1, tzinfo=ls.timezone.utc))
                            .total_seconds() / 60) - 100 * 1440)
    r = ls._verify_product(p, "automotive")
    assert r["decision"] == "PASS" and any(x.startswith("new_listing") for x in r["reasons"])


def test_flat_price_few_winners_is_private_label():
    p = _prod(shares={"A": 50, "B": 30, "C": 20})
    p["stats"]["max"] = list(p["stats"]["current"])   # max == current == low -> 0% range
    r = ls._verify_product(p, "automotive")
    assert any("flat Buy Box" in x for x in r["reasons"])


class FakeClient:
    def find_products(self, selection):
        return {"asinList": ["S1"], "totalResults": 1}

    def _request(self, endpoint, params, estimated_cost):
        if endpoint == "product":
            return {"products": [{"offers": [{"sellerId": "SMALL"}, {"sellerId": "BIG"}], "liveOffersOrder": [0, 1]}]}
        if params.get("storefront"):
            return {"sellers": {"SMALL": {"asinList": ["X1", "X2", "X3"]}}}
        return {"sellers": {"SMALL": {"sellerName": "tiny", "currentRatingCount": [0, 0, 1, 4]},
                            "BIG": {"sellerName": "big", "currentRatingCount": [9, 9, 9, 5000]}}}


def test_brand_foundation_records_open_brands(tmp_path, monkeypatch):
    monkeypatch.setattr(ls, "BRAND_STATS", tmp_path / "b.json")
    monkeypatch.setattr(ls, "STOREFRONT_CACHE", tmp_path / "s.json")
    monkeypatch.setattr(ls, "catalog_lookup", lambda s, a: {"X1": {"brand": "OpenCo", "title": "Thing"},
                                                             "X2": {"brand": "ShutCo", "title": "Thing"},
                                                             "X3": {"brand": "OpenCo", "title": "Other"}})
    monkeypatch.setattr(ls, "_eligibility_map", lambda asins: {
        a: EligibilityResult(a, S.ELIGIBLE if a == "X1" else S.NOT_ELIGIBLE, [], [], True, None) for a in asins})
    ls._brand_foundation(FakeClient(), SimpleNamespace(available=1000))
    stats = ls._load_brand_stats()
    assert stats["OpenCo"]["eligible"] == 1 and stats["ShutCo"]["gated"] == 1
    assert "SMALL" in __import__("json").loads((tmp_path / "s.json").read_text())
