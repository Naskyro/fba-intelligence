"""Deal ranker — sorts RA opportunities and recommends order quantities.

Ranking logic:
  Primary:   ROI % descending
  Secondary: monthly_sold descending (higher demand is better when ROI is equal)
  Tertiary:  seller_count_fba ascending (fewer competitors is better)

Order quantity recommendation:
  - Estimate your share of monthly demand: monthly_sold / (seller_count_fba + 1)
  - Start with 2× your share (enough for one full replenishment cycle)
  - Cap by available capital: floor(available_capital / source_cost)
  - Minimum order: 1 unit (you must decide whether it's worth packing)
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from app.core.arbitrage.deal import DealGate, RaDeal


@dataclass(frozen=True)
class RankedDeal:
    rank: int
    deal: RaDeal
    recommended_order_qty: Optional[int]
    order_rationale: str
    estimated_monthly_units_your_share: Optional[Decimal]
    estimated_monthly_profit: Optional[Decimal]


def rank_deals(
    deals: list[RaDeal],
    available_capital: Optional[Decimal] = None,
    min_order_qty: int = 1,
    max_order_qty: int = 500,
) -> list[RankedDeal]:
    """Rank viable deals and attach order quantity recommendations.

    Gated and Amazon-on-listing deals are excluded from the ranked list.
    REJECT deals are shown at the bottom, flagged, with qty=0.
    """
    viable = [d for d in deals if d.gate in (DealGate.PASS, DealGate.WARN)]
    rejected = [d for d in deals if d.gate == DealGate.REJECT]
    # Gated / Amazon are omitted entirely

    def _sort_key(d: RaDeal):
        sold = d.monthly_sold_estimate or 0
        fba = d.seller_count_fba or 99
        return (-d.roi_pct, -sold, fba)

    viable.sort(key=_sort_key)

    ranked: list[RankedDeal] = []

    for i, deal in enumerate(viable, start=1):
        qty, rationale, share, monthly_profit = _recommend_qty(
            deal, available_capital, min_order_qty, max_order_qty
        )
        ranked.append(RankedDeal(
            rank=i,
            deal=deal,
            recommended_order_qty=qty,
            order_rationale=rationale,
            estimated_monthly_units_your_share=share,
            estimated_monthly_profit=monthly_profit,
        ))

    # Append rejected deals at the bottom without a rank that implies viability
    for deal in rejected:
        ranked.append(RankedDeal(
            rank=0,
            deal=deal,
            recommended_order_qty=0,
            order_rationale="REJECTED: " + "; ".join(deal.gate_reasons),
            estimated_monthly_units_your_share=None,
            estimated_monthly_profit=None,
        ))

    return ranked


def _recommend_qty(
    deal: RaDeal,
    available_capital: Optional[Decimal],
    min_qty: int,
    max_qty: int,
) -> tuple[Optional[int], str, Optional[Decimal], Optional[Decimal]]:
    """Return (qty, rationale, share, monthly_profit)."""
    reasons = []

    # Demand share estimate
    share: Optional[Decimal] = None
    if deal.monthly_sold_estimate is not None and deal.monthly_sold_estimate > 0:
        fba_sellers = max((deal.seller_count_fba or 1), 1)
        share = Decimal(str(deal.monthly_sold_estimate)) / Decimal(str(fba_sellers + 1))
        # 2 months of your share = one comfortable replenishment cycle
        demand_qty = int(share * 2)
        reasons.append(f"{deal.monthly_sold_estimate} units/mo ÷ {fba_sellers+1} sellers → {share:.0f} units/mo your share; 2× = {demand_qty}")
    else:
        demand_qty = min_qty
        reasons.append("Demand unknown — starting with minimum qty")

    qty = max(min_qty, min(demand_qty, max_qty))

    # Capital cap
    if available_capital is not None and deal.source_cost > 0:
        capital_cap = int(available_capital / deal.source_cost)
        if capital_cap < qty:
            qty = max(min_qty, capital_cap)
            reasons.append(f"Capital-capped at {capital_cap} units (${available_capital:.0f} available)")

    monthly_profit: Optional[Decimal] = None
    if share is not None:
        monthly_profit = (share * deal.contribution).quantize(Decimal("0.01"))

    return qty, " | ".join(reasons), share, monthly_profit
