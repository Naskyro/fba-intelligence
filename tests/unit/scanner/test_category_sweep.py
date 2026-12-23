from types import SimpleNamespace

from scripts import category_sweep as cs
from app.providers.amazon_sp.eligibility import EligibilityStatus


def test_classify():
    r = lambda b, s: {"brand": b, "status": s}
    assert cs.classify([r("a", "eligible"), r("b", "eligible"), r("c", "gated")]) == "open"
    assert cs.classify([r("a", "gated"), r("b", "gated"), r("c", "gated"), r("d", "eligible")]) == "gated"
    assert cs.classify([r("a", "gated"), r("a", "gated"), r("a", "gated")]) == "mixed"   # one brand only
    assert cs.classify([r("a", "hard"), r("b", "hard"), r("c", "gated")]) == "hard"
    assert cs.classify([]) == "unknown"


class FakeClient:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def find_products(self, selection):
        cid = selection["categories_include"][0]
        return {"asinList": [f"B{cid % 1000:03d}{i:06d}" for i in range(4)]}


def test_sweep_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "CATEGORY_GATES", tmp_path / "c.json")
    monkeypatch.setattr(cs.ls, "BRAND_STATS", tmp_path / "b.json")
    monkeypatch.setattr(cs.ls, "CATEGORIES", {"Toys & Games": 165793011})
    monkeypatch.setattr(cs, "EXTRA_CATEGORIES", {"Grocery & Gourmet Food": 16310101})
    monkeypatch.setattr(cs, "KeepaClient", FakeClient)
    monkeypatch.setattr(cs.ls, "_get_with_retry", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(cs.time, "sleep", lambda s: None)
    monkeypatch.setattr(cs, "catalog_lookup", lambda st, asins: {a: {"brand": f"Brand{a[-1]}"} for a in asins})

    def elig(asins):
        out = {}
        for a in asins:
            toys = a.startswith("B011")
            out[a] = SimpleNamespace(
                status=EligibilityStatus.ELIGIBLE if toys else EligibilityStatus.NOT_ELIGIBLE,
                reasons=[] if toys else [f"Approval required | Request approval: https://sc/approve?asin={a}"])
        return out
    monkeypatch.setattr(cs.ls, "_eligibility_map", elig)
    out = cs.run(per_cat=4)
    assert out["Toys & Games"]["verdict"] == "open"
    assert out["Grocery & Gourmet Food"]["verdict"] == "gated" and out["Grocery & Gourmet Food"]["approval_url"]
