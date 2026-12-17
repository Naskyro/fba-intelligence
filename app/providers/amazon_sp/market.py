"""Live Buy Box / offers (Product Pricing API) and exact FBA fees (Product Fees API).

Both use the batch endpoints (20 ASINs per call) and respect Amazon's rate limits:
  POST /batches/products/pricing/v0/itemOffers   0.1 req/s  (20 ASINs each)
  POST /products/fees/v0/feesEstimate            0.5 req/s  (20 ASINs each)

Responses are parsed defensively; any ASIN that fails comes back with an "error"
key instead of raising, so one bad listing never breaks a scan.
"""
from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

import httpx

from app.providers.amazon_sp.eligibility import SP_API_HOST, _access_token

AMAZON_SELLER_ID = "ATVPDKIKX0DER"
BATCH = 20


def _post(settings, path: str, body: Any) -> Any:
    for attempt in range(4):
        resp = httpx.post(f"{SP_API_HOST}{path}", json=body, timeout=40,
                          headers={"x-amz-access-token": _access_token(settings)})
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp.json()
        time.sleep(10 * (attempt + 1))
    resp.raise_for_status()


def _amount(obj: dict | None) -> Decimal | None:
    if not obj or obj.get("Amount") is None:
        return None
    return Decimal(str(obj["Amount"]))


def _parse_offers(payload: dict) -> dict:
    summary = payload.get("Summary") or {}
    offers = payload.get("Offers") or []

    bb = None
    for p in summary.get("BuyBoxPrices") or []:
        if (p.get("condition") or "").lower() == "new":
            bb = _amount(p.get("LandedPrice")) or _amount(p.get("ListingPrice"))
            break

    fba_count = fbm_count = 0
    for n in summary.get("NumberOfOffers") or []:
        if (n.get("condition") or "").lower() != "new":
            continue
        if (n.get("fulfillmentChannel") or "").lower() == "amazon":
            fba_count += int(n.get("OfferCount") or 0)
        else:
            fbm_count += int(n.get("OfferCount") or 0)

    winner = next((o for o in offers if o.get("IsBuyBoxWinner")), None)
    return {
        "bb_price": bb,
        "fba_offers": fba_count,
        "fbm_offers": fbm_count,
        "total_offers": summary.get("TotalOfferCount"),
        "bb_winner_id": winner.get("SellerId") if winner else None,
        "bb_winner_is_amazon": bool(winner and winner.get("SellerId") == AMAZON_SELLER_ID),
        "bb_winner_is_fba": bool(winner and winner.get("IsFulfilledByAmazon")),
        "amazon_on_listing": any(o.get("SellerId") == AMAZON_SELLER_ID for o in offers),
    }


def live_offers(settings, asins: list[str]) -> dict[str, dict]:
    """Live Buy Box price/winner and FBA offer counts straight from Amazon."""
    out: dict[str, dict] = {}
    mp = settings.sp_api_marketplace_id
    for i in range(0, len(asins), BATCH):
        chunk = asins[i:i + BATCH]
        body = {"requests": [{
            "uri": f"/products/pricing/v0/items/{a}/offers", "method": "GET",
            "MarketplaceId": mp, "ItemCondition": "New", "CustomerType": "Consumer",
        } for a in chunk]}
        try:
            data = _post(settings, "/batches/products/pricing/v0/itemOffers", body)
        except Exception as exc:
            for a in chunk:
                out[a] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            continue
        for a, r in zip(chunk, data.get("responses") or []):
            code = (r.get("status") or {}).get("statusCode")
            body_ = r.get("body") or {}
            payload = body_.get("payload") or body_
            asin = (r.get("request") or {}).get("Asin") or payload.get("ASIN") or a
            if code and code != 200:
                out[asin] = {"error": f"HTTP {code}: {str(body_.get('errors') or body_)[:200]}"}
            else:
                out[asin] = _parse_offers(payload)
        if i + BATCH < len(asins):
            time.sleep(10.5)
    return out


def fee_estimates(settings, prices: dict[str, Decimal]) -> dict[str, dict]:
    """Amazon's own FBA fee estimate at the given sell price, per ASIN."""
    out: dict[str, dict] = {}
    mp = settings.sp_api_marketplace_id
    items = list(prices.items())
    for i in range(0, len(items), BATCH):
        chunk = items[i:i + BATCH]
        body = [{
            "IdType": "ASIN", "IdValue": a,
            "FeesEstimateRequest": {
                "MarketplaceId": mp, "IsAmazonFulfilled": True, "Identifier": a,
                "PriceToEstimateFees": {
                    "ListingPrice": {"CurrencyCode": "USD", "Amount": float(p)},
                    "Shipping": {"CurrencyCode": "USD", "Amount": 0},
                },
            },
        } for a, p in chunk]
        try:
            data = _post(settings, "/products/fees/v0/feesEstimate", body)
        except Exception as exc:
            for a, _ in chunk:
                out[a] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            continue
        results = data if isinstance(data, list) else (data.get("payload") or data.get("FeesEstimateResult") or [])
        for (a, _), r in zip(chunk, results):
            ident = (r.get("FeesEstimateIdentifier") or {}).get("IdValue") or a
            est = r.get("FeesEstimate") or {}
            if r.get("Status") != "Success" or not est:
                out[ident] = {"error": str(r.get("Error") or r)[:200]}
                continue
            details = {d.get("FeeType"): _amount(d.get("FinalFee")) or Decimal("0")
                       for d in est.get("FeeDetailList") or []}
            out[ident] = {
                "total": _amount(est.get("TotalFeesEstimate")),
                "referral": details.get("ReferralFee", Decimal("0")),
                "fba": details.get("FBAFees", Decimal("0")),
                "closing": details.get("VariableClosingFee", Decimal("0")),
            }
        if i + BATCH < len(items):
            time.sleep(2.2)
    return out
