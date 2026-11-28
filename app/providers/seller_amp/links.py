"""Seller Amp SAS deep-link builder.

Seller Amp does not have a queryable API — it is a browser extension.
This module builds URLs that launch the SAS extension pre-populated with
an ASIN, your source cost, and your planned selling price.

When the user clicks a link in the dashboard, the SAS extension opens and
shows: eligibility check, buy-box competition, profit at the given prices,
and Amazon's fee breakdown — without any manual entry.

Reference: https://selleramp.com/integrations/sas-extension-integration-instructions/

The integration token (tp_integration_token) is optional unless SellerAmp
has issued one for this tool.  For personal use the direct URL format also works.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional
from urllib.parse import urlencode


MARKETPLACE_DOMAINS = {
    "amazon.com": "US",
    "amazon.co.uk": "GB",
    "amazon.de": "DE",
    "amazon.fr": "FR",
    "amazon.es": "ES",
    "amazon.it": "IT",
    "amazon.ca": "CA",
}

SAS_BASE_URL = "https://sas.selleramp.com/sas/lookup"


def build_sas_url(
    asin: str,
    source_cost: Optional[Decimal] = None,
    sell_price: Optional[Decimal] = None,
    source_url: Optional[str] = None,
    marketplace: str = "amazon.com",
    integration_token: Optional[str] = None,
) -> str:
    """Build a Seller Amp SAS deep link for a given ASIN.

    Parameters
    ----------
    asin : str
        Amazon ASIN.
    source_cost : Decimal, optional
        Your purchase price from the retailer.  Pre-fills the cost field in SAS.
    sell_price : Decimal, optional
        Your planned selling price.  Pre-fills the sale price field in SAS.
    source_url : str, optional
        URL or free text of where the product was sourced (e.g. the Walmart listing URL).
        Pre-fills the source field in SAS for your records.
    marketplace : str
        Amazon marketplace identifier (default: amazon.com).
    integration_token : str, optional
        Token issued by SellerAmp for third-party integrations.  Leave None for personal use.
    """
    params: dict[str, str] = {"asin": asin}

    if source_cost is not None:
        params["sas_cost_price"] = f"{source_cost:.2f}"
    if sell_price is not None:
        params["sas_sale_price"] = f"{sell_price:.2f}"
    if source_url:
        params["source_url"] = source_url
    if integration_token:
        params["tp_integration_token"] = integration_token

    # Marketplace override
    country = MARKETPLACE_DOMAINS.get(marketplace, "US")
    if country != "US":
        params["marketplace"] = country

    return f"{SAS_BASE_URL}?{urlencode(params)}"


def build_sas_search_url(
    search_term: str,
    source_cost: Optional[Decimal] = None,
    marketplace: str = "amazon.com",
    integration_token: Optional[str] = None,
) -> str:
    """Build a SAS URL using a barcode or search term instead of an ASIN."""
    params: dict[str, str] = {"search_term": search_term}
    if source_cost is not None:
        params["sas_cost_price"] = f"{source_cost:.2f}"
    if integration_token:
        params["tp_integration_token"] = integration_token
    country = MARKETPLACE_DOMAINS.get(marketplace, "US")
    if country != "US":
        params["marketplace"] = country
    return f"{SAS_BASE_URL}?{urlencode(params)}"


def attach_sas_links(
    deals,  # list[RaDeal]
    source_url_map: Optional[dict[str, str]] = None,
    integration_token: Optional[str] = None,
    marketplace: str = "amazon.com",
) -> list:
    """Attach Seller Amp URLs to a list of RaDeal objects (returns new list).

    Parameters
    ----------
    deals : list[RaDeal]
    source_url_map : dict[asin, url], optional
        Maps ASINs to their retailer source URL for the SAS source field.
    """
    from dataclasses import replace
    result = []
    for deal in deals:
        src_url = (source_url_map or {}).get(deal.asin)
        url = build_sas_url(
            asin=deal.asin,
            source_cost=deal.source_cost,
            sell_price=deal.recommended_sell_price,
            source_url=src_url,
            marketplace=marketplace,
            integration_token=integration_token,
        )
        result.append(replace(deal, seller_amp_url=url))
    return result
