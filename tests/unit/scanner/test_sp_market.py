"""Parsing + profit math for live Amazon Buy Box / fee data (no network)."""
from decimal import Decimal
from types import SimpleNamespace

from app.providers.amazon_sp import market
from tests.unit.scanner.test_live_scan_verify import ls

SETTINGS = SimpleNamespace(sp_api_marketplace_id="ATVPDKIKX0DER")


def _offers_payload(bb=30.0, fba=4, winner="A1", winner_fba=True):
    return {"Summary": {"TotalOfferCount": fba + 1,
                        "BuyBoxPrices": [{"condition": "New", "LandedPrice": {"Amount": bb}}] if bb else [],
                        "NumberOfOffers": [{"condition": "new", "fulfillmentChannel": "Amazon", "OfferCount": fba},
                                           {"condition": "new", "fulfillmentChannel": "Merchant", "OfferCount": 1}]},
            "Offers": [{"SellerId": winner, "IsBuyBoxWinner": True, "IsFulfilledByAmazon": winner_fba}]}


def test_parse_offers():
    o = market._parse_offers(_offers_payload())
    assert o["bb_price"] == Decimal("30.0") and o["fba_offers"] == 4 and o["fbm_offers"] == 1
    assert o["bb_winner_is_fba"] and not o["bb_winner_is_amazon"]


def test_live_offers_batch_parsing(monkeypatch):
    def fake_post(settings, path, body):
        return {"responses": [{"status": {"statusCode": 200}, "request": {"Asin": "B1"},
                               "body": {"payload": _offers_payload(winner=market.AMAZON_SELLER_ID)}},
                              {"status": {"statusCode": 400}, "request": {"Asin": "B2"}, "body": {"errors": ["bad"]}}]}
    monkeypatch.setattr(market, "_post", fake_post)
    out = market.live_offers(SETTINGS, ["B1", "B2"])
    assert out["B1"]["bb_winner_is_amazon"] is True
    assert "error" in out["B2"]


def test_fee_estimates_parsing(monkeypatch):
    def fake_post(settings, path, body):
        return [{"Status": "Success", "FeesEstimateIdentifier": {"IdValue": "B1"},
                 "FeesEstimate": {"TotalFeesEstimate": {"Amount": 9.5},
                                  "FeeDetailList": [{"FeeType": "ReferralFee", "FinalFee": {"Amount": 4.5}},
                                                    {"FeeType": "FBAFees", "FinalFee": {"Amount": 5.0}}]}}]
    monkeypatch.setattr(market, "_post", fake_post)
    f = market.fee_estimates(SETTINGS, {"B1": Decimal("30")})["B1"]
    assert f["total"] == Decimal("9.5") and f["referral"] == Decimal("4.5") and f["fba"] == Decimal("5.0")


def _cand():
    return {"asin": "B1", "decision": "CANDIDATE", "reasons": [], "my_30d": 20, "bb_winners_90": 4}


def _patch(monkeypatch, offers, fees):
    monkeypatch.setattr(ls, "live_offers", lambda s, a: {"B1": offers})
    monkeypatch.setattr(ls, "fee_estimates", lambda s, p: {"B1": fees})


def test_apply_live_uses_amazon_fees(monkeypatch):
    _patch(monkeypatch, market._parse_offers(_offers_payload(bb=30.0)),
           {"total": Decimal("9.50"), "referral": Decimal("4.50"), "fba": Decimal("5.00"), "closing": Decimal("0")})
    c = _cand()
    ls._apply_live_amazon([c])
    assert c["fee_source"] == "amazon" and c["decision"] == "CANDIDATE"
    # payout = 30 - (9.50 + 0.30 + 0.20 + 0.30) - 2.10 = 17.60 ; today-ROI cap (17.60 - 0.525)/1.25 = 13.66
    assert Decimal("10") < c["max_cogs"] <= Decimal("13.66")


def test_apply_live_rejects_amazon_buy_box(monkeypatch):
    _patch(monkeypatch, market._parse_offers(_offers_payload(winner=market.AMAZON_SELLER_ID)), {})
    c = _cand()
    ls._apply_live_amazon([c])
    assert c["decision"] == "PASS" and "amazon_holds_buy_box_now" in c["reasons"]


def test_apply_live_rejects_no_buy_box_and_few_fba(monkeypatch):
    _patch(monkeypatch, market._parse_offers(_offers_payload(bb=None)), {})
    c = _cand(); ls._apply_live_amazon([c])
    assert c["decision"] == "PASS"
    _patch(monkeypatch, market._parse_offers(_offers_payload(fba=2)), {})
    c = _cand(); ls._apply_live_amazon([c])
    assert c["decision"] == "PASS"
