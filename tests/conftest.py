"""Global pytest configuration and shared fixtures."""
from __future__ import annotations

import os
from decimal import Decimal
from typing import Generator

import pytest

# Ensure no live API calls during testing
os.environ.setdefault("KEEPA_LIVE_MODE", "false")
os.environ.setdefault("KEEPA_TOKEN_BUDGET", "0")
os.environ.setdefault("STORE_RAW_PAYLOADS", "false")
os.environ.setdefault("APP_ENV", "development")


@pytest.fixture(scope="session")
def base_assumptions():
    """Standard assumption set for financial tests."""
    from app.core.finance.assumptions import AdvertisingMode, AssumptionSet
    return AssumptionSet(
        label="test_base",
        selling_price=Decimal("29.99"),
        referral_fee_rate=Decimal("0.15"),
        fba_fulfillment_fee=Decimal("4.00"),
        storage_fee_per_unit=Decimal("0.25"),
        inbound_shipping_per_unit=Decimal("0.25"),
        return_rate=Decimal("0.05"),
        return_refund_fraction=Decimal("1.0"),
        return_processing_fee=Decimal("1.00"),
        landed_cost=Decimal("7.00"),
        advertising_mode=AdvertisingMode.DIRECT_TACOS,
        tacos_rate=Decimal("0.12"),
    )


@pytest.fixture(scope="session")
def synthetic_standard_product():
    from tests.fixtures.keepa.synthetic_products import SYNTHETIC_STANDARD_PRODUCT
    return SYNTHETIC_STANDARD_PRODUCT


@pytest.fixture(scope="session")
def parsed_standard_product(synthetic_standard_product):
    from app.providers.keepa.parser import parse_product
    return parse_product(synthetic_standard_product)
