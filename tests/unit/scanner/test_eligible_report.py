from types import SimpleNamespace

from scripts import eligible_report as er
from app.providers.amazon_sp.eligibility import EligibilityStatus


def test_report_combines_sources(tmp_path, monkeypatch):
    data = tmp_path / "data"; data.mkdir()
    (data / "asin_targets.csv").write_text("asin,max_buy,price,monthly_sold,title\nB0AAAAAAA1,12.5,30,100,Game\n", encoding="utf-8")
    (data / "auto_ungate_list.csv").write_text("Brand,ASIN\nFoo,B0AAAAAAA2\nBar,B0AAAAAAA3\n", encoding="utf-8")
    monkeypatch.setattr(er, "DATA", data)
    monkeypatch.setattr(er, "REPORT", tmp_path / "rep.json")
    monkeypatch.setattr(er.ls, "REPO", tmp_path)
    (tmp_path / "digests").mkdir()
    monkeypatch.setattr(er.ls, "BRAND_STATS", tmp_path / "b.json")
    monkeypatch.setattr(er.ls, "ELIG_CACHE", tmp_path / "e.json")
    er.save_json(er.ls.ELIG_CACHE, {"B0AAAAAAA4": {"status": "ELIGIBLE", "reasons": [], "ts": 0}})
    ok = {"B0AAAAAAA1", "B0AAAAAAA4"}
    monkeypatch.setattr(er.ls, "_eligibility_map", lambda asins: {
        a: SimpleNamespace(status=EligibilityStatus.ELIGIBLE if a in ok else EligibilityStatus.NOT_ELIGIBLE, reasons=[])
        for a in asins})
    monkeypatch.setattr(er, "catalog_lookup", lambda s, asins: {
        "B0AAAAAAA1": {"brand": "Codenames", "title": "Codenames Board Game 2nd Edition"},
        "B0AAAAAAA4": {"brand": "Elmer's", "title": "Elmer's Glue Sticks 30 Count"}})
    rep = er.run()
    assert {r["asin"] for r in rep["eligible"]} == ok
    assert rep["eligible"][0]["asin"] == "B0AAAAAAA1" and rep["eligible"][0]["max_buy"] == 12.5
    assert rep["checked"] == 4 and rep["gated"] == 2
    assert any(k.startswith("Codenames") for k in rep["keywords"]) and any("Elmer" in k for k in rep["keywords"])
    assert (tmp_path / "digests" / "eligible_asins.csv").exists()


def test_rank_flags_and_max_buy(monkeypatch):
    import httpx

    class R:
        def json(self):
            return {"tokensLeft": 900, "products": [
                {"asin": "B0AAAAAAA1", "monthlySold": 300, "referralFeePercentage": 15,
                 "fbaFees": {"pickAndPackFee": 400}, "stats": {"current": [-1, 3000, 0, 50000], "avg90": [-1, 3000]}},
                {"asin": "B0AAAAAAA2", "monthlySold": 900, "referralFeePercentage": 15,
                 "fbaFees": {"pickAndPackFee": 400}, "stats": {"current": [2500, 3000, 0, 20000], "avg90": [-1, 3000]}}]}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    monkeypatch.setattr(er.ls.settings, "keepa_api_key", "k", raising=False)
    out = er.rank([{"asin": "B0AAAAAAA1", "title": "A"}, {"asin": "B0AAAAAAA2", "title": "B"}])
    assert [o["asin"] for o in out] == ["B0AAAAAAA1", "B0AAAAAAA2"]     # Amazon-sold one sorted last
    assert out[1]["flags"] == "AMAZON SELLS" and out[0]["flags"] == ""
    assert out[0]["max_buy"] == round((30 * 0.85 - 4 - 0.6 - 3) / 1.07, 2)
