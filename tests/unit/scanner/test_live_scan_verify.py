"""Guards for the live scanner's Buy Box / private-label rules."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("live_scan", Path(__file__).resolve().parents[3] / "scripts" / "live_scan.py")
ls = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ls)


def _prod(bb=3000, shares=None, brand="Acme", count=5):
    cur = [-1] * 36
    cur[3], cur[11], cur[18] = 5000, count, bb
    avg = list(cur)
    mins = [-1] * 36
    mins[18] = [0, bb]
    return {
        "asin": "B000TEST01", "brand": brand, "title": "t", "monthlySold": 300, "packageWeight": 400,
        "stats": {"current": cur, "avg30": avg, "avg90": avg, "min": mins, "buyBoxPrice": bb,
                  "buyBoxStats": {k: {"percentageWon": v} for k, v in (shares or {"A": 40, "B": 35, "C": 25}).items()}},
    }


def test_no_buy_box_is_dropped():
    assert ls._verify_product(_prod(bb=-1), "automotive") is None


def test_gated_brand_is_dropped():
    assert ls._verify_product(_prod(brand="Stanley"), "home_and_kitchen") is None


def test_single_seller_dominant_is_private_label_risk():
    r = ls._verify_product(_prod(shares={"A": 92, "B": 5, "C": 3}), "automotive")
    assert r["decision"] == "PASS"
    assert any(x.startswith("private_label_risk") for x in r["reasons"])


def test_low_rotation_rejected():
    r = ls._verify_product(_prod(shares={"A": 100}), "automotive")
    assert r["decision"] == "PASS"
    assert any(x.startswith("low_bb_rotation") for x in r["reasons"])


def test_amazon_share_read_from_buy_box_stats():
    r = ls._verify_product(_prod(shares={"A": 30, "B": 30, "C": 20, "ATVPDKIKX0DER": 20}), "automotive")
    assert r["amazon_bb_share"] == 20.0
    assert r["bb_winners_90"] == 3


def test_zero_velocity_rejected():
    p = _prod()
    p["monthlySold"] = None
    p["stats"]["current"][3] = 2_000_000
    r = ls._verify_product(p, "automotive")
    assert r["decision"] == "PASS"


def test_multipack_and_kits_rejected():
    assert ls._is_multipack("Lucas Oil Extreme Duty Gun Oil 5 Piece Kit")
    assert ls._is_multipack("EXPO Dry Erase Cleaner, 8oz Spray Bottle [Pack of 8]")
    assert ls._is_multipack("GE LED Bulbs 24-Pack")
    assert ls._is_multipack("Single item", items=24)
    assert not ls._is_multipack("Rubbermaid Brilliance Food Storage Container, 9.6 Cup")
    assert not ls._is_multipack("Crayola Kitchen Play Mat")  # 'kit' inside a word is fine


def test_brand_learning(tmp_path, monkeypatch):
    from app.providers.amazon_sp.eligibility import EligibilityResult, EligibilityStatus as S
    monkeypatch.setattr(ls, "BRAND_STATS", tmp_path / "b.json")
    cat = {f"A{i}": {"brand": "GatedCo"} for i in range(3)} | {"B0": {"brand": "OpenCo"}}
    el = {a: EligibilityResult(a, S.NOT_ELIGIBLE, ["x | Request approval: https://u"], [], True, None) for a in list(cat)[:3]}
    el["B0"] = EligibilityResult("B0", S.ELIGIBLE, [], [], True, None)
    stats = ls._record_brand_stats(cat, el)
    assert ls._gated_brands_learned(stats) == {"GatedCo"}
    assert stats["GatedCo"]["approval_url"] == "https://u"


def test_seller_bundles_rejected():
    assert ls._is_multipack("10 Panasonic CR123A 3V CR 123A Industrial Lithium Batteries")
    assert ls._is_multipack("3 - Lucas Extreme Duty Gun Oil 1oz Needle")
    assert ls._is_multipack("Lucas Extreme Duty 4oz Bore Solvent, Gun Oil, CLP & 1oz Needle Oiler, Grease Tube")
    assert ls._is_multipack("Duracell AA Batteries, 24 Count")
    assert not ls._is_multipack("WD-40 Multi-Use Product Spray, 12 oz")


def test_price_band_enforced():
    assert ls._verify_product(_prod(bb=5500), "automotive") is None   # $55 > $50
    assert ls._verify_product(_prod(bb=ls.PF_PRICE_MIN - 100), "automotive") is None   # below the band floor
    assert ls._verify_product(_prod(bb=3000), "automotive") is not None


def test_buy_plan_respects_budget_and_caps():
    from decimal import Decimal as D
    cands = [{"asin": f"A{i}", "title": "t", "max_cogs": D("12.00"), "my_30d": 40, "P": D("30"),
              "all_in_fees": D("10"), "prep_freight": D("2.10")} for i in range(5)]
    plan = ls._buy_plan(cands)
    assert plan["allocated"] <= D("700")
    assert all(ln["spend"] <= D("700") * D("0.35") for ln in plan["lines"])
    assert all(ln["qty"] <= 40 for ln in plan["lines"])
    assert plan["lines"][0]["est_profit"] == (D("30") - D("10") - D("2.10") - D("12.00")) * plan["lines"][0]["qty"]


def test_ungate_status_overrides_learning():
    import time as _t
    now = _t.time()
    stats = {"A": {"gated": 5, "eligible": 0, "ts": now, "ungate_status": "approved"},
             "B": {"gated": 1, "eligible": 0, "ts": now, "ungate_status": "invoice", "ungate_ts": now},
             "C": {"gated": 5, "eligible": 0, "ts": now}}
    assert ls._gated_brands_learned(stats) == {"B", "C"}


def test_ungate_signals_counts_small_sellers(tmp_path, monkeypatch):
    monkeypatch.setattr(ls, "BRAND_STATS", tmp_path / "b.json")
    ls.save_json(ls.BRAND_STATS, {"Acme": {"gated": 4, "eligible": 0, "approval_url":
                                            "https://x/approve?asin=B000000001"}})

    class L:
        available = 10_000

    class C:
        def _request(self, path, params, estimated_cost=0):
            if path == "product":
                return {"products": [{"asin": "B000000001", "liveOffersOrder": [0, 1, 2],
                                      "offers": [{"sellerId": "S1"}, {"sellerId": "S2"}, {"sellerId": "S3"}]}]}
            return {"sellers": {"S1": {"currentRatingCount": 5}, "S2": {"currentRatingCount": 12},
                                "S3": {"currentRatingCount": 900}}}

    monkeypatch.setattr(ls, "_get_with_retry", lambda f, *a, **k: f(*a, **k))
    ls._ungate_signals(C(), L())
    v = ls.load_json(ls.BRAND_STATS, {})["Acme"]
    assert v["small_sellers"] == ["S1", "S2"] and v["listing_sellers"] == 3
