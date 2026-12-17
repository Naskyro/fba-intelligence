"""Amazon SP-API eligibility / restrictions checker.

Checks whether YOUR seller account can list a given ASIN.
Runs in OFFLINE (stub) mode until SP-API credentials are configured.

Required credentials (set in .env):
    SP_API_REFRESH_TOKEN
    SP_API_LWA_APP_ID
    SP_API_LWA_CLIENT_SECRET
    SP_API_SELLER_ID        (Merchant Token)
    SP_API_MARKETPLACE_ID   (default ATVPDKIKX0DER = US)

Offline mode behaviour:
    Returns EligibilityResult with status=UNKNOWN and a clear message.
    Never silently passes as eligible when credentials are absent.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class EligibilityStatus(str, Enum):
    ELIGIBLE = "ELIGIBLE"           # You can list this ASIN
    NOT_ELIGIBLE = "NOT_ELIGIBLE"   # You cannot list this ASIN (gated)
    UNKNOWN = "UNKNOWN"             # Credentials not configured / check not run
    ERROR = "ERROR"                 # SP-API returned an error


@dataclass(frozen=True)
class EligibilityResult:
    asin: str
    status: EligibilityStatus
    reasons: list[str]
    condition_types: list[str]      # e.g. ["new", "used"] if partially restricted
    checked_live: bool              # True = came from SP-API; False = stub/cache
    raw_response: Optional[dict]    # None unless store_raw_payloads=True


def check_eligibility(
    asin: str,
    marketplace_id: str = "ATVPDKIKX0DER",  # US default
) -> EligibilityResult:
    """Check listing eligibility for one ASIN.

    Returns UNKNOWN if SP-API credentials are not configured.
    Returns NOT_ELIGIBLE if the API says you are restricted.
    """
    settings = _get_settings()

    if not settings.sp_api_configured:
        return EligibilityResult(
            asin=asin,
            status=EligibilityStatus.UNKNOWN,
            reasons=["SP-API credentials not configured. Set SP_API_* variables in .env after your Amazon account is verified."],
            condition_types=[],
            checked_live=False,
            raw_response=None,
        )

    return _live_check(asin, marketplace_id, settings)


def check_eligibility_batch(
    asins: list[str],
    marketplace_id: str = "ATVPDKIKX0DER",
) -> dict[str, EligibilityResult]:
    """Check eligibility for multiple ASINs. Returns dict keyed by ASIN."""
    return {asin: check_eligibility(asin, marketplace_id) for asin in asins}


SP_API_HOST = "https://sellingpartnerapi-na.amazon.com"
LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
_token_cache: dict[str, float | str] = {}


def _access_token(settings) -> str:
    """Exchange the refresh token for an LWA access token (cached ~55 min)."""
    import time
    import httpx

    if _token_cache.get("token") and time.time() < float(_token_cache.get("expires", 0)):
        return str(_token_cache["token"])
    resp = httpx.post(LWA_TOKEN_URL, data={
        "grant_type": "refresh_token",
        "refresh_token": settings.sp_api_refresh_token,
        "client_id": settings.sp_api_lwa_app_id,
        "client_secret": settings.sp_api_lwa_client_secret,
    }, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    _token_cache["token"] = data["access_token"]
    _token_cache["expires"] = time.time() + int(data.get("expires_in", 3600)) - 300
    return data["access_token"]


def _live_check(asin: str, marketplace_id: str, settings) -> EligibilityResult:
    """Call SP-API Listings Restrictions (2021-08-01) for one ASIN.

    Uses LWA-only auth — AWS SigV4 signing is no longer required by Amazon.
    """
    import time
    import httpx

    try:
        token = _access_token(settings)
        params = {
            "asin": asin,
            "sellerId": settings.sp_api_seller_id,
            "marketplaceIds": marketplace_id,
            "conditionType": "new_new",
        }
        for attempt in range(3):
            resp = httpx.get(f"{SP_API_HOST}/listings/2021-08-01/restrictions", params=params,
                             headers={"x-amz-access-token": token}, timeout=20)
            if resp.status_code != 429:
                break
            time.sleep(1.5 * (attempt + 1))
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        detail = ""
        if isinstance(exc, httpx.HTTPStatusError):
            detail = f" {exc.response.text[:300]}"
        return EligibilityResult(
            asin=asin,
            status=EligibilityStatus.ERROR,
            reasons=[f"SP-API error: {type(exc).__name__}: {exc}{detail}"[:500]],
            condition_types=[],
            checked_live=True,
            raw_response=None,
        )

    restrictions = payload.get("restrictions") or []
    raw = payload if settings.store_raw_payloads else None
    if not restrictions:
        return EligibilityResult(asin=asin, status=EligibilityStatus.ELIGIBLE, reasons=[],
                                 condition_types=["new"], checked_live=True, raw_response=raw)

    reasons = []
    for r in restrictions:
        for reason in r.get("reasons") or []:
            msg = reason.get("message") or reason.get("reasonCode") or "Restricted"
            links = [l.get("resource") for l in reason.get("links") or [] if l.get("resource")]
            reasons.append(f"{msg} | Request approval: {links[0]}" if links else msg)
    return EligibilityResult(
        asin=asin,
        status=EligibilityStatus.NOT_ELIGIBLE,
        reasons=reasons or ["Restricted"],
        condition_types=[r.get("conditionType", "") for r in restrictions],
        checked_live=True,
        raw_response=raw,
    )


def _get_settings():
    from app.config.settings import get_settings
    return get_settings()
