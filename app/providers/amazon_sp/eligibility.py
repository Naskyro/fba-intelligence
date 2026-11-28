"""Amazon SP-API eligibility / restrictions checker.

Checks whether YOUR seller account can list a given ASIN.
Runs in OFFLINE (stub) mode until SP-API credentials are configured.

Required credentials (set in .env):
    SP_API_REFRESH_TOKEN
    SP_API_LWA_APP_ID
    SP_API_LWA_CLIENT_SECRET
    SP_API_AWS_ACCESS_KEY
    SP_API_AWS_SECRET_KEY
    SP_API_ROLE_ARN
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


def _live_check(asin: str, marketplace_id: str, settings) -> EligibilityResult:
    """Make a real SP-API getListingsRestrictions call."""
    try:
        import boto3
        from sp_api.api import ListingsRestrictions
        from sp_api.base import Marketplaces, SellingApiException
        from sp_api.base.credential_provider import RefreshTokenCredentialProvider
    except ImportError:
        return EligibilityResult(
            asin=asin,
            status=EligibilityStatus.ERROR,
            reasons=["python-amazon-sp-api package not installed. Run: pip install python-amazon-sp-api"],
            condition_types=[],
            checked_live=False,
            raw_response=None,
        )

    try:
        credentials = dict(
            refresh_token=settings.sp_api_refresh_token,
            lwa_app_id=settings.sp_api_lwa_app_id,
            lwa_client_secret=settings.sp_api_lwa_client_secret,
            aws_access_key=settings.sp_api_aws_access_key,
            aws_secret_key=settings.sp_api_aws_secret_key,
            role_arn=settings.sp_api_role_arn,
        )
        api = ListingsRestrictions(credentials=credentials, marketplace=Marketplaces.US)
        resp = api.get_listings_restrictions(asin=asin, sellerId=settings.sp_api_seller_id,
                                             conditionType="new_new")
        restrictions = resp.payload.get("restrictions", [])
        if not restrictions:
            return EligibilityResult(
                asin=asin,
                status=EligibilityStatus.ELIGIBLE,
                reasons=[],
                condition_types=["new"],
                checked_live=True,
                raw_response=resp.payload if settings.store_raw_payloads else None,
            )
        reasons = []
        for r in restrictions:
            for msg in r.get("reasons", []):
                reasons.append(msg.get("message", str(msg)))
        return EligibilityResult(
            asin=asin,
            status=EligibilityStatus.NOT_ELIGIBLE,
            reasons=reasons,
            condition_types=[r.get("conditionType", "") for r in restrictions],
            checked_live=True,
            raw_response=resp.payload if settings.store_raw_payloads else None,
        )
    except Exception as exc:
        return EligibilityResult(
            asin=asin,
            status=EligibilityStatus.ERROR,
            reasons=[f"SP-API error: {exc}"],
            condition_types=[],
            checked_live=True,
            raw_response=None,
        )


def _get_settings():
    from app.config.settings import get_settings
    return get_settings()
