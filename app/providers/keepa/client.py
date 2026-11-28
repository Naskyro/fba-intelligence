"""Keepa API client with budget enforcement, rate limiting, and credential redaction.

LIVE REQUESTS ARE BLOCKED UNLESS:
  1. KEEPA_LIVE_MODE=true
  2. KEEPA_TOKEN_BUDGET > 0
  3. KEEPA_API_KEY is set to a real key

The client never logs or stores the raw API key.  All URLs in logs and
database records have the key replaced with ***REDACTED***.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.config.settings import get_settings
from app.providers.keepa.rate_limiter import KeepaRateLimiter
from app.providers.keepa.token_accounting import BudgetExceededError, BudgetLedger, LiveModeDisabledError

_KEY_RE = re.compile(r"(key=)[^&]+")


def _redact_url(url: str) -> str:
    """Remove API key from a URL for safe logging."""
    return _KEY_RE.sub(r"\1***REDACTED***", url)


def _request_hash(endpoint: str, params: dict[str, Any]) -> str:
    """Deterministic SHA-256 of normalized request parameters (key excluded)."""
    safe_params = {k: v for k, v in params.items() if k != "key"}
    payload = json.dumps({"endpoint": endpoint, "params": safe_params}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


ENDPOINT_TOKEN_COSTS = {
    "product": 1,       # per ASIN, minimum
    "finder": 10,       # base + 1 per 100 ASINs returned
    "bestsellers": 50,
    "search": 10,
    "category": 1,
}


class KeepaClient:
    """Budget-controlled Keepa API client.

    Instantiate once per ingestion session and reuse.  The client enforces
    the token budget, rate-limits requests, and records all requests.
    """

    BASE_URL = "https://api.keepa.com"

    def __init__(
        self,
        ledger: BudgetLedger,
        rate_limiter: Optional[KeepaRateLimiter] = None,
    ) -> None:
        settings = get_settings()
        self._settings = settings
        self._ledger = ledger
        self._rate_limiter = rate_limiter or KeepaRateLimiter(plan_rate=settings.keepa_plan_rate)
        self._http = httpx.Client(timeout=30.0)

    def _check_live_permitted(self) -> None:
        s = self._settings
        if not s.keepa_live_permitted:
            if not s.keepa_has_credentials:
                raise LiveModeDisabledError("No KEEPA_API_KEY configured.")
            if not s.keepa_live_mode:
                raise LiveModeDisabledError(
                    "KEEPA_LIVE_MODE is false. Set to true and provide a token budget to enable live requests."
                )
            if s.keepa_token_budget <= 0:
                raise LiveModeDisabledError(
                    "KEEPA_TOKEN_BUDGET is 0. Set a positive budget to enable live requests."
                )

    def get_products(
        self,
        asins: list[str],
        domain: Optional[int] = None,
        history: bool = True,
        days: Optional[int] = None,
        stats: Optional[int] = None,
    ) -> dict[str, Any]:
        """Retrieve product data for up to 100 ASINs.

        Parameters
        ----------
        asins : list[str]
            ASINs to request.  Max 100 per call.
        domain : int, optional
            Keepa domain ID (default: from settings, 1=US).
        history : bool
            Whether to include full price/rank history.
        days : int, optional
            Limit history to the most recent N days.
        stats : int, optional
            Include stats for the last N days.

        Returns
        -------
        dict
            Raw Keepa response (not stored unless STORE_RAW_PAYLOADS=true).
        """
        self._check_live_permitted()
        if not asins:
            return {}
        if len(asins) > 100:
            raise ValueError("get_products supports at most 100 ASINs per call.")

        estimated_cost = len(asins)  # 1 token/ASIN minimum
        params: dict[str, Any] = {
            "asin": ",".join(asins),
            "domain": domain or self._settings.keepa_domain,
            "history": 1 if history else 0,
        }
        if days is not None:
            params["days"] = days
        if stats is not None:
            params["stats"] = stats
        if not history:
            estimated_cost = max(1, len(asins) // 2)  # rough; actual depends on content

        return self._request("product", params, estimated_cost)

    def find_products(
        self,
        selection: dict[str, Any],
        domain: Optional[int] = None,
    ) -> dict[str, Any]:
        """Call the Product Finder (/query) endpoint.

        Base cost: 10 tokens + 1 per 100 ASINs returned.

        Parameters
        ----------
        selection : dict
            Product Finder filter JSON — see Keepa API docs for valid fields.
            e.g. {"categories_include": [1055398], "sort": [["current_SALES","asc"]],
                  "current_NEW_gte": 1500, "current_NEW_lte": 7500, "page": 0}
        domain : int, optional
            Keepa domain (default: from settings; 1=US).
        """
        self._check_live_permitted()
        estimated_cost = 50  # conservative; actual = 10 + 1/100 ASINs returned
        # Pass selection as a plain string — httpx will URL-encode it once in the query string
        query_params: dict[str, Any] = {
            "domain": domain or self._settings.keepa_domain,
            "selection": json.dumps(selection, separators=(",", ":")),
        }
        return self._request("query", query_params, estimated_cost)

    def search_products(self, query: str, domain: Optional[int] = None) -> dict[str, Any]:
        """Search Keepa product catalog by keyword (10 tokens)."""
        self._check_live_permitted()
        params = {
            "type": "product",
            "term": query,
            "domain": domain or self._settings.keepa_domain,
        }
        return self._request("search", params, estimated_cost=10)

    def get_category(self, category_id: int, domain: Optional[int] = None) -> dict[str, Any]:
        """Retrieve category metadata (1 token)."""
        self._check_live_permitted()
        params = {
            "category": category_id,
            "domain": domain or self._settings.keepa_domain,
        }
        return self._request("category", params, estimated_cost=1)

    def _request(
        self,
        endpoint: str,
        params: dict[str, Any],
        estimated_cost: int,
    ) -> dict[str, Any]:
        """Make a rate-limited, budget-enforced GET request to Keepa."""
        # Reserve tokens before sending
        reservation_id = self._ledger.reserve(
            estimated_cost,
            description=f"{endpoint} {list(params.keys())}",
        )

        # Rate-limit wait
        self._rate_limiter.wait_for_tokens(estimated_cost)

        # Build URL with API key (key NEVER appears in logs)
        url = f"{self.BASE_URL}/{endpoint}"
        full_params = dict(params)
        full_params["key"] = self._settings.keepa_api_key
        req_hash = _request_hash(endpoint, params)
        requested_at = datetime.now(timezone.utc)

        try:
            response = self._http.get(url, params=full_params)
            response_at = datetime.now(timezone.utc)
            latency_ms = int((response_at - requested_at).total_seconds() * 1000)
            response.raise_for_status()
            data: dict[str, Any] = response.json()

            # Extract token accounting from response
            tokens_consumed = data.get("tokensConsumed", estimated_cost)
            tokens_left = data.get("tokensLeft", 0)
            refill_rate = data.get("refillRate", self._settings.keepa_plan_rate)

            # Confirm in ledger and update rate limiter
            self._ledger.confirm(reservation_id, tokens_consumed)
            self._rate_limiter.record_response(tokens_left, refill_rate)

            return data

        except httpx.HTTPStatusError as exc:
            # Request reached server; tokens may have been consumed
            self._ledger.release_uncertain(reservation_id)
            raise
        except Exception as exc:
            # Request may not have reached server; release reservation
            self._ledger.release(reservation_id)
            raise

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "KeepaClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()
