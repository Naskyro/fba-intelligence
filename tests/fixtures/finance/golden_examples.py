"""Golden financial examples used in unit tests.

These examples are fixed reference calculations.  They must never be modified
to make a failing test pass.  If a calculation changes, the golden example must
be explicitly reviewed and the change justified.

All values are Decimal.  Rounding convention: 2 decimal places (cents) for
monetary outputs, 4 decimal places for rates/margins.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.finance.assumptions import AdvertisingMode, AssumptionSet, LandedCostComponents

# ── Golden Example 1: Simple base case, direct TACoS mode ─────────────────────
# Selling price: $29.99
# Referral fee: 15% = $4.50
# FBA fulfillment: $4.00
# Storage/inbound: $0.50 combined
# Return rate: 5%, full refund
# Return processing fee: $1.00
# Landed cost: $7.00
# TACoS: 12%
#
# Fees:
#   referral        = 29.99 × 0.15 = $4.50 (rounded)
#   fulfillment     = $4.00
#   storage+inbound = $0.50
#   return_loss     = 0.05 × (1.00 × 29.99 + 1.00) = 0.05 × 30.99 = $1.55
#
# Advertising (direct TACoS):
#   spend = 29.99 × 0.12 = $3.60 (rounded)
#
# Pre-ad contribution:
#   29.99 − 4.50 − 4.00 − 0.50 − 1.55 − 7.00 − 0 = $12.44
#
# Contribution:
#   12.44 − 3.60 = $8.84
#
# Contribution margin:
#   8.84 / 29.99 ≈ 0.2948 (29.48%)
GOLDEN_1_ASSUMPTIONS = AssumptionSet(
    label="golden_1_base_case_tacos",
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

GOLDEN_1_EXPECTED = {
    "referral_fee": Decimal("4.50"),
    "fba_fulfillment_fee": Decimal("4.00"),
    "storage_fee": Decimal("0.25"),
    "inbound_shipping": Decimal("0.25"),
    "return_loss": Decimal("1.55"),
    "advertising_spend_per_unit": Decimal("3.60"),
    "pre_ad_contribution": Decimal("12.44"),
    "contribution": Decimal("8.84"),
    # 8.84 / 29.99 = 0.29476... -> rounds to 0.2948
    "contribution_margin": Decimal("0.2948"),
}


# ── Golden Example 2: Derived advertising mode ────────────────────────────────
# Same product as Example 1 but advertising via CPC/CVR/share mode.
# CPC: $0.80, CVR: 12%, attributed share: 80%
#
# CPA = 0.80 / 0.12 = $6.6667
# spend_per_unit = 6.6667 × 0.80 = $5.3333 → $5.33 (rounded)
# effective_tacos = 5.33 / 29.99 ≈ 0.1777
#
# Pre-ad contribution same as Example 1 (no advertising yet): $12.44
# Contribution: 12.44 − 5.33 = $7.11
# Margin: 7.11 / 29.99 ≈ 0.2371
#
# Break-even CPC:
#   pre_ad_contribution × CVR / attributed_share
#   = 12.44 × 0.12 / 0.80 = 1.4928 / 0.80 = $1.866 → $1.87 (rounded)
GOLDEN_2_ASSUMPTIONS = AssumptionSet(
    label="golden_2_derived_advertising",
    selling_price=Decimal("29.99"),
    referral_fee_rate=Decimal("0.15"),
    fba_fulfillment_fee=Decimal("4.00"),
    storage_fee_per_unit=Decimal("0.25"),
    inbound_shipping_per_unit=Decimal("0.25"),
    return_rate=Decimal("0.05"),
    return_refund_fraction=Decimal("1.0"),
    return_processing_fee=Decimal("1.00"),
    landed_cost=Decimal("7.00"),
    advertising_mode=AdvertisingMode.DERIVED,
    cpc=Decimal("0.80"),
    conversion_rate=Decimal("0.12"),
    advertising_attributed_sales_share=Decimal("0.80"),
)

GOLDEN_2_EXPECTED = {
    "pre_ad_contribution": Decimal("12.44"),
    "advertising_spend_per_unit": Decimal("5.33"),
    "contribution": Decimal("7.11"),
    "contribution_margin": Decimal("0.2371"),
    "break_even_cpc": Decimal("1.87"),
}


# ── Golden Example 3: Itemized landed cost ────────────────────────────────────
# Manufacturing: $4.50, Packaging: $0.75, Freight: $1.00, Duties: $0.50,
# Prep/labeling: $0.25 → total $7.00 (matches golden_1 landed cost)
GOLDEN_3_ASSUMPTIONS = AssumptionSet(
    label="golden_3_itemized_landed_cost",
    selling_price=Decimal("29.99"),
    referral_fee_rate=Decimal("0.15"),
    fba_fulfillment_fee=Decimal("4.00"),
    storage_fee_per_unit=Decimal("0.25"),
    inbound_shipping_per_unit=Decimal("0.25"),
    return_rate=Decimal("0.05"),
    return_refund_fraction=Decimal("1.0"),
    return_processing_fee=Decimal("1.00"),
    landed_cost_components=LandedCostComponents(
        manufacturing=Decimal("4.50"),
        packaging=Decimal("0.75"),
        freight=Decimal("1.00"),
        duties=Decimal("0.50"),
        prep_and_labeling=Decimal("0.25"),
    ),
    advertising_mode=AdvertisingMode.DIRECT_TACOS,
    tacos_rate=Decimal("0.12"),
)

GOLDEN_3_EXPECTED = {
    "landed_cost_total": Decimal("7.00"),
    "contribution": Decimal("8.84"),  # same as golden_1
}


# ── Golden Example 4: Zero contribution edge case ─────────────────────────────
# High costs making contribution negative — should REJECT
GOLDEN_4_ASSUMPTIONS = AssumptionSet(
    label="golden_4_negative_contribution",
    selling_price=Decimal("15.00"),
    referral_fee_rate=Decimal("0.15"),
    fba_fulfillment_fee=Decimal("5.50"),
    storage_fee_per_unit=Decimal("0.50"),
    inbound_shipping_per_unit=Decimal("0.50"),
    return_rate=Decimal("0.08"),
    return_refund_fraction=Decimal("1.0"),
    return_processing_fee=Decimal("1.00"),
    landed_cost=Decimal("6.00"),
    advertising_mode=AdvertisingMode.DIRECT_TACOS,
    tacos_rate=Decimal("0.15"),
)

GOLDEN_4_EXPECTED = {
    "contribution_negative": True,  # contribution < 0
    "gate_reject": True,
}


# ── Golden Example 5: Mature product, low advertising ─────────────────────────
# Higher price, established product, low TACoS
GOLDEN_5_ASSUMPTIONS = AssumptionSet(
    label="golden_5_mature_product",
    selling_price=Decimal("39.99"),
    referral_fee_rate=Decimal("0.15"),
    fba_fulfillment_fee=Decimal("5.00"),
    storage_fee_per_unit=Decimal("0.30"),
    inbound_shipping_per_unit=Decimal("0.20"),
    return_rate=Decimal("0.03"),
    return_refund_fraction=Decimal("1.0"),
    return_processing_fee=Decimal("0.80"),
    landed_cost=Decimal("9.00"),
    advertising_mode=AdvertisingMode.DIRECT_TACOS,
    tacos_rate=Decimal("0.08"),
    target_contribution_margin=Decimal("0.20"),
    minimum_contribution_margin=Decimal("0.10"),
)
