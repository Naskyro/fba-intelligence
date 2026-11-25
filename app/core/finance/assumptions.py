"""Versioned financial assumption sets.

All monetary values are stored as Decimal to avoid floating-point rounding errors.
Rates are stored as Decimal fractions (0.20 = 20%).

An AssumptionSet is immutable once created.  Callers must create a new set when
parameters change, so every calculation result can reference the assumption
version that produced it.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional
from uuid import uuid4


class AdvertisingMode(str, Enum):
    """Mutually exclusive advertising calculation modes."""
    DIRECT_TACOS = "direct_tacos"
    """TACoS supplied directly as a fraction of revenue."""
    DERIVED = "derived"
    """TACoS derived from CPC, CVR, and advertising-attributed sales share."""


class Currency(str, Enum):
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"


@dataclass(frozen=True)
class LandedCostComponents:
    """Itemized landed-cost inputs.  All values are per-unit Decimal amounts in the currency."""
    manufacturing: Decimal = Decimal("0")
    customization: Decimal = Decimal("0")
    packaging: Decimal = Decimal("0")
    freight: Decimal = Decimal("0")
    duties: Decimal = Decimal("0")
    tariffs: Decimal = Decimal("0")
    customs_brokerage: Decimal = Decimal("0")
    inspection: Decimal = Decimal("0")
    prep_and_labeling: Decimal = Decimal("0")
    domestic_transportation: Decimal = Decimal("0")
    other: Decimal = Decimal("0")

    def total(self) -> Decimal:
        return (
            self.manufacturing
            + self.customization
            + self.packaging
            + self.freight
            + self.duties
            + self.tariffs
            + self.customs_brokerage
            + self.inspection
            + self.prep_and_labeling
            + self.domestic_transportation
            + self.other
        )


@dataclass(frozen=True)
class AssumptionSet:
    """
    A versioned, immutable collection of financial assumptions.

    Every calculation result must reference the ``version_id`` of the
    AssumptionSet that produced it.  When assumptions change, create a new set.
    """
    # Identity
    version_id: str = field(default_factory=lambda: str(uuid4()))
    label: str = "default"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    currency: Currency = Currency.USD

    # Pricing
    selling_price: Decimal = Decimal("0")
    """Gross selling price charged to the customer."""

    # Fees (as fractions of selling price, 0–1)
    referral_fee_rate: Decimal = Decimal("0.15")
    """Amazon referral fee as a fraction of selling price (e.g. 0.15 = 15%)."""

    # Fulfillment fees (absolute, per unit)
    fba_fulfillment_fee: Decimal = Decimal("0")
    """Amazon FBA pick-and-pack / fulfillment fee per unit."""
    storage_fee_per_unit: Decimal = Decimal("0")
    """Monthly storage fee allocated per unit (average)."""
    inbound_shipping_per_unit: Decimal = Decimal("0")
    """Inbound shipping from supplier to Amazon FC, per unit."""

    # Returns
    return_rate: Decimal = Decimal("0")
    """Expected return rate as a fraction of units sold (0–1)."""
    return_processing_fee: Decimal = Decimal("0")
    """Amazon return-processing fee per returned unit."""
    return_refund_fraction: Decimal = Decimal("1")
    """Fraction of selling price refunded to customer on return (usually 1.0)."""

    # Landed cost
    landed_cost: Optional[Decimal] = None
    """Convenience field for a single landed-cost total. Use when itemization is not needed."""
    landed_cost_components: Optional[LandedCostComponents] = None
    """Itemized landed cost. When provided, overrides landed_cost for the total."""

    # Variable operating expenses beyond fees and cost (per unit)
    other_variable_expense: Decimal = Decimal("0")
    """Other per-unit variable expenses NOT already included in landed cost or fees."""

    # Fixed operating costs (per accounting period – typically monthly)
    monthly_fixed_costs: Decimal = Decimal("0")

    # Advertising – choose exactly one mode
    advertising_mode: AdvertisingMode = AdvertisingMode.DIRECT_TACOS

    # Direct TACoS mode
    tacos_rate: Decimal = Decimal("0")
    """Total ACoS (advertising spend / total revenue) as a fraction (0–1)."""

    # Derived advertising mode (used when advertising_mode == DERIVED)
    cpc: Decimal = Decimal("0")
    """Cost per click in currency units."""
    conversion_rate: Decimal = Decimal("0")
    """Conversion rate: orders per click (0–1)."""
    advertising_attributed_sales_share: Decimal = Decimal("0")
    """Fraction of units sold that are attributed to advertising (0–1)."""

    # Inventory / demand
    units_per_order: int = 1
    expected_monthly_units: Optional[Decimal] = None
    """Expected monthly unit sales. Required for cash-flow simulation."""

    # Capital and risk limits (None = unconfigured / must return BLOCKED_UNCONFIGURED)
    max_launch_capital: Optional[Decimal] = None
    validation_loss_budget: Optional[Decimal] = None
    max_adverse_scenario_loss: Optional[Decimal] = None
    cash_reserve_rate: Decimal = Decimal("0.20")
    """Fraction of available cash to hold in reserve (default 20%)."""
    max_payback_months: Optional[int] = None
    """Maximum acceptable payback period in months (default 12)."""

    # Thresholds (business policy)
    target_contribution_margin: Decimal = Decimal("0.20")
    """Target mature contribution margin (20%)."""
    minimum_contribution_margin: Decimal = Decimal("0.10")
    """Minimum acceptable contribution margin (10%)."""

    def effective_landed_cost(self) -> Decimal:
        """Return the per-unit landed cost from either itemized components or the flat field."""
        if self.landed_cost_components is not None:
            return self.landed_cost_components.total()
        if self.landed_cost is not None:
            return self.landed_cost
        return Decimal("0")

    def fingerprint(self) -> str:
        """Deterministic SHA-256 fingerprint of the numeric assumption values (not version_id)."""
        payload = {
            "selling_price": str(self.selling_price),
            "referral_fee_rate": str(self.referral_fee_rate),
            "fba_fulfillment_fee": str(self.fba_fulfillment_fee),
            "storage_fee_per_unit": str(self.storage_fee_per_unit),
            "inbound_shipping_per_unit": str(self.inbound_shipping_per_unit),
            "return_rate": str(self.return_rate),
            "return_processing_fee": str(self.return_processing_fee),
            "return_refund_fraction": str(self.return_refund_fraction),
            "landed_cost": str(self.effective_landed_cost()),
            "other_variable_expense": str(self.other_variable_expense),
            "monthly_fixed_costs": str(self.monthly_fixed_costs),
            "advertising_mode": self.advertising_mode.value,
            "tacos_rate": str(self.tacos_rate),
            "cpc": str(self.cpc),
            "conversion_rate": str(self.conversion_rate),
            "advertising_attributed_sales_share": str(self.advertising_attributed_sales_share),
            "cash_reserve_rate": str(self.cash_reserve_rate),
            "target_contribution_margin": str(self.target_contribution_margin),
            "minimum_contribution_margin": str(self.minimum_contribution_margin),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
