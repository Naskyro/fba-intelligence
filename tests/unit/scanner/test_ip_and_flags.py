"""IP-risk cliff detection, hazmat/meltable/oversize flags, dated-product warnings."""
from app.core.sourcing.ip_risk import offer_count_cliff, is_ip_risk_brand
from tests.unit.scanner.test_live_scan_verify import _prod, ls

NOW = 10_000_000
DAY = 1440


def test_cliff_detected():
    hist = [NOW - 30 * DAY, 20, NOW - 29 * DAY, 21, NOW - 28 * DAY, 9, NOW - 10 * DAY, 10]
    assert offer_count_cliff(hist, NOW) is not None


def test_gradual_change_is_not_cliff():
    hist = [NOW - 60 * DAY, 10, NOW - 40 * DAY, 9, NOW - 20 * DAY, 8, NOW - 5 * DAY, 7]
    assert offer_count_cliff(hist, NOW) is None


def test_old_cliff_ignored():
    hist = [NOW - 400 * DAY, 30, NOW - 399 * DAY, 5]
    assert offer_count_cliff(hist, NOW) is None


def test_ip_brand():
    assert is_ip_risk_brand("Nike") and not is_ip_risk_brand("Rubbermaid")


def test_hazmat_meltable_oversize_rejected():
    for extra, key in [({"hazardousMaterials": [{"aspect": "x"}]}, "hazmat"),
                       ({"isHeatSensitive": True}, "meltable"),
                       ({"packageLength": 600, "packageWidth": 300, "packageHeight": 200}, "oversize")]:
        p = _prod(); p.update(extra)
        r = ls._verify_product(p, "automotive")
        assert r["decision"] == "PASS" and any(x.startswith(key) for x in r["reasons"]), key


def test_dated_product_warning():
    p = _prod(); p["title"] = "Equate Vitamin D3 Gummies"
    r = ls._verify_product(p, "health_and_household")
    assert any("shelf life" in w for w in r["warnings"])


def test_starter_profit_floor_is_three_dollars():
    if ls.STARTER:
        assert ls.cfg.min_profit_today == ls.Decimal("3.00")


def test_recovered_drop_is_not_cliff():
    hist = [NOW - 30 * DAY, 20, NOW - 29 * DAY, 8, NOW - 20 * DAY, 18]
    assert offer_count_cliff(hist, NOW) is None
