"""Paper-trading scorer — implements the exact formulas from the spec.

Decision flow:
  1. Stage 1 filters (cheap, no offer data needed)
  2. Stage 2 filters (after offer fetch)
  3. max_cogs / suggested_qty computation
  4. PASS / CANDIDATE / BUY decision

All thresholds are config values, not constants.  Every call receives a
ScoringConfig which is frozen at prediction time and recorded in the DB.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional


CENT = Decimal("0.01")
ZERO = Decimal("0")


# ---------------------------------------------------------------------------
# Config — all thresholds editable; changing any creates a new config_version
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ScoringConfig:
    version: str                        # config_version identifier
    prep_per_unit: Decimal = Decimal("1.20")
    freight_per_unit: Decimal = Decimal("0.90")
    placement_est: Decimal = Decimal("0.30")
    returns_reserve_pct: Decimal = Decimal("0.01")  # 1% of price
    sell_through_haircut: Decimal = Decimal("0.70")  # new-seller discount
    stress_pct: Decimal = Decimal("0.90")           # 90% of P for P_stress

    min_profit_stressed: Decimal = Decimal("2.50")  # $ min profit at P_stress
    min_roi_stressed: Decimal = Decimal("0.20")     # 20% ROI on landed, stressed
    min_profit_today: Decimal = Decimal("4.00")     # $ min profit at P
    min_roi_today: Decimal = Decimal("0.25")        # 25% ROI on landed, today (RA realistic)

    # Stage 1 thresholds
    min_price: Decimal = Decimal("15.00")
    min_monthly_sold: int = 60
    max_price_inflation: Decimal = Decimal("1.15")  # P ≤ 1.15 × bb_avg_90
    min_bb_low_ratio: Decimal = Decimal("0.80")     # bb_low_90 ≥ 0.80 × P
    max_amazon_bb_share: Decimal = Decimal("0.30")  # Amazon's BB share ≤ 30%

    # Stage 2 thresholds
    # RA sweet spot ($20-$50): up to 15 competitive FBA sellers is normal
    # for high-velocity items; above 15 the listing is saturated
    max_competitive_fba: int = 15
    max_fba_offer_growth_30d: Decimal = Decimal("0.50")  # 50% growth allowed

    # Excluded lists (slugs)
    excluded_categories: tuple = ()
    excluded_brands: tuple = ()
    hazmat_brands: tuple = ()

    # Batch budget (Phase 2)
    batch_budget: Decimal = Decimal("500.00")
    max_sku_pct: Decimal = Decimal("0.35")
    min_skus: int = 3

    fee_card_version: str = "2026"
    storage_days: int = 60              # days of storage to estimate
    storage_month: int = 6              # month for peak/non-peak determination

    @property
    def pf(self) -> Decimal:
        """Total per-unit prep + freight cost."""
        return self.prep_per_unit + self.freight_per_unit


# ---------------------------------------------------------------------------
# Input snapshot (what Keepa provides for one ASIN)
# ---------------------------------------------------------------------------

@dataclass
class AsinSnapshot:
    asin: str
    taken_at: datetime
    size_tier: str
    ship_weight_oz: float
    category: str                   # fee category slug
    brand: str = ""

    # Buy box
    bb_price: Optional[Decimal] = None      # current Buy Box (new FBA preferred)
    bb_avg_90: Optional[Decimal] = None     # 90-day average
    bb_low_90: Optional[Decimal] = None     # 90-day low
    amazon_bb_share_90: Optional[Decimal] = None  # Amazon's share 0.0–1.0

    # Demand
    monthly_sold: Optional[int] = None
    monthly_sold_missing: bool = True
    sales_rank: Optional[int] = None

    # Competition
    fba_offers: Optional[int] = None        # total FBA offer count
    competitive_fba: Optional[int] = None  # FBA offers within 2% of BB
    fba_offers_30d_ago: Optional[int] = None   # for growth check

    # Optional: supplier cost (Phase 2)
    supplier_cost: Optional[Decimal] = None
    case_pack: Optional[int] = None

    # Cubic footage (for storage estimate)
    cubic_feet: float = 0.10        # default for a typical item

    # Exclusion flags
    is_excluded: bool = False
    excluded_reason: str = ""


# ---------------------------------------------------------------------------
# Scoring result
# ---------------------------------------------------------------------------

@dataclass
class ScoringResult:
    asin: str
    snapshot_id: Optional[int]
    created_at: datetime
    as_of: datetime
    is_backtest: bool
    model_version: str
    config_version: str
    fee_card_version: str
    decision: str               # "PASS", "CANDIDATE", "BUY"
    reasons: list[str]          # all failing reasons

    P: Optional[Decimal]
    P_stress: Optional[Decimal]
    fees_P: Optional[Decimal]
    fees_stress: Optional[Decimal]
    payout_P: Optional[Decimal]
    payout_stress: Optional[Decimal]
    max_cogs: Optional[Decimal]
    my_30d: Optional[Decimal]
    suggested_qty: Optional[int]

    # Stage that caused PASS, or None if CANDIDATE/BUY
    fail_stage: Optional[str] = None

    def to_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v)
                for k, v in self.__dict__.items()}


# ---------------------------------------------------------------------------
# Scorer
# ---------------------------------------------------------------------------

def _estimate_monthly_from_bsr(bsr: int) -> int:
    """Estimate monthly unit sales from Best Sellers Rank.
    Based on empirical Amazon US data across general product categories.
    """
    if bsr <= 500:       return 3000
    if bsr <= 1_000:     return 2000
    if bsr <= 3_000:     return 1000
    if bsr <= 5_000:     return 600
    if bsr <= 10_000:    return 350
    if bsr <= 20_000:    return 200
    if bsr <= 50_000:    return 120
    if bsr <= 100_000:   return 70
    if bsr <= 200_000:   return 40
    if bsr <= 500_000:   return 20
    return 10


class Scorer:
    """Stateless scorer.  Instantiate once per config version."""

    def __init__(self, config: ScoringConfig):
        from app.core.scoring.fee_card import get_fee_card
        self.cfg = config
        self.fee_card = get_fee_card(config.fee_card_version)

    def score(
        self,
        snap: AsinSnapshot,
        is_backtest: bool = False,
        snapshot_id: Optional[int] = None,
        model_version: str = "v1",
    ) -> ScoringResult:
        now = datetime.utcnow()
        reasons: list[str] = []

        def _result(decision: str, fail_stage: Optional[str] = None, **kwargs) -> ScoringResult:
            return ScoringResult(
                asin=snap.asin,
                snapshot_id=snapshot_id,
                created_at=now,
                as_of=snap.taken_at,
                is_backtest=is_backtest,
                model_version=model_version,
                config_version=self.cfg.version,
                fee_card_version=self.cfg.fee_card_version,
                decision=decision,
                reasons=reasons,
                fail_stage=fail_stage,
                **kwargs,
            )

        # --- Exclusion gate ------------------------------------------------
        if snap.is_excluded:
            reasons.append(f"excluded:{snap.excluded_reason}")
            return _result("PASS", "excluded",
                           P=snap.bb_price, P_stress=None, fees_P=None, fees_stress=None,
                           payout_P=None, payout_stress=None,
                           max_cogs=None, my_30d=None, suggested_qty=None)

        P = snap.bb_price
        if P is None:
            reasons.append("missing:bb_price")
            return _result("PASS", "stage1",
                           P=None, P_stress=None, fees_P=None, fees_stress=None,
                           payout_P=None, payout_stress=None,
                           max_cogs=None, my_30d=None, suggested_qty=None)

        # --- Stage 1 -------------------------------------------------------
        stage1_fail = self._stage1(snap, P, reasons)
        if stage1_fail:
            return _result("PASS", "stage1",
                           P=P, P_stress=None, fees_P=None, fees_stress=None,
                           payout_P=None, payout_stress=None,
                           max_cogs=None, my_30d=None, suggested_qty=None)

        # --- Compute financials (needed for Stage 2 and scoring) -----------
        P_stress = self._p_stress(P, snap.bb_low_90)
        fees_P = self._fees(P, snap)
        fees_stress = self._fees(P_stress, snap)
        payout_P = P - fees_P - self.cfg.pf
        payout_stress = P_stress - fees_stress - self.cfg.pf

        # --- Stage 2 -------------------------------------------------------
        stage2_fail = self._stage2(snap, reasons)
        if stage2_fail:
            return _result("PASS", "stage2",
                           P=P, P_stress=P_stress, fees_P=fees_P, fees_stress=fees_stress,
                           payout_P=payout_P, payout_stress=payout_stress,
                           max_cogs=None, my_30d=None, suggested_qty=None)

        # --- max_cogs and my_30d ------------------------------------------
        max_cogs = self._max_cogs(payout_P, payout_stress)
        my_30d = self._my_30d(snap)
        suggested_qty = self._suggested_qty(my_30d, snap.case_pack)

        if max_cogs <= ZERO:
            reasons.append(f"max_cogs={max_cogs:.2f} ≤ 0")
            return _result("PASS", "stage2",
                           P=P, P_stress=P_stress, fees_P=fees_P, fees_stress=fees_stress,
                           payout_P=payout_P, payout_stress=payout_stress,
                           max_cogs=max_cogs, my_30d=my_30d, suggested_qty=suggested_qty)

        # --- BUY check (requires supplier cost) ---------------------------
        if snap.supplier_cost is not None:
            if self._is_buy(snap, max_cogs, my_30d):
                return _result("BUY",
                               P=P, P_stress=P_stress, fees_P=fees_P, fees_stress=fees_stress,
                               payout_P=payout_P, payout_stress=payout_stress,
                               max_cogs=max_cogs, my_30d=my_30d, suggested_qty=suggested_qty)
            else:
                reasons.append(f"supplier_cost ${snap.supplier_cost:.2f} > max_cogs ${max_cogs:.2f}")

        return _result("CANDIDATE",
                       P=P, P_stress=P_stress, fees_P=fees_P, fees_stress=fees_stress,
                       payout_P=payout_P, payout_stress=payout_stress,
                       max_cogs=max_cogs, my_30d=my_30d, suggested_qty=suggested_qty)

    # -----------------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------------

    def _p_stress(self, P: Decimal, bb_low_90: Optional[Decimal]) -> Decimal:
        stressed = (P * self.cfg.stress_pct).quantize(CENT, ROUND_HALF_UP)
        if bb_low_90 is not None:
            return min(stressed, bb_low_90)
        return stressed

    def _fees(self, price: Decimal, snap: AsinSnapshot) -> Decimal:
        """fees(x) = referral + fba + placement + storage + returns_reserve"""
        referral = self.fee_card.referral_fee(snap.category, price)
        fba = self.fee_card.fba_fee(snap.size_tier, snap.ship_weight_oz, price)
        storage = self.fee_card.storage_fee(
            snap.cubic_feet, self.cfg.storage_days,
            snap.size_tier, self.cfg.storage_month
        )
        returns_reserve = (self.cfg.returns_reserve_pct * price).quantize(CENT, ROUND_HALF_UP)
        return referral + fba + self.cfg.placement_est + storage + returns_reserve

    def _max_cogs(self, payout_P: Decimal, payout_stress: Decimal) -> Decimal:
        pf = self.cfg.pf
        candidates = [
            payout_stress - self.cfg.min_profit_stressed,
            (payout_stress - self.cfg.min_roi_stressed * pf) / (Decimal("1") + self.cfg.min_roi_stressed),
            payout_P - self.cfg.min_profit_today,
            (payout_P - self.cfg.min_roi_today * pf) / (Decimal("1") + self.cfg.min_roi_today),
        ]
        return min(candidates).quantize(CENT, ROUND_HALF_UP)

    def _my_30d(self, snap: AsinSnapshot) -> Optional[Decimal]:
        if snap.monthly_sold is None or snap.monthly_sold_missing:
            return None
        sold = Decimal(str(snap.monthly_sold))
        amazon_share = snap.amazon_bb_share_90 or ZERO
        comp_fba = max(snap.competitive_fba or 1, 1)
        return (sold * (Decimal("1") - amazon_share) / (Decimal(str(comp_fba)) + Decimal("1"))
                * self.cfg.sell_through_haircut).quantize(CENT, ROUND_HALF_UP)

    def _suggested_qty(self, my_30d: Optional[Decimal], case_pack: Optional[int]) -> Optional[int]:
        if my_30d is None or my_30d <= 0:
            return None
        raw = int(2 * my_30d)
        if case_pack and case_pack > 0:
            raw = (raw // case_pack) * case_pack
        return max(raw, 1)

    def _stage1(self, snap: AsinSnapshot, P: Decimal, reasons: list[str]) -> bool:
        """Return True if the ASIN should be PASSed (failed Stage 1)."""
        failed = False

        if P < self.cfg.min_price:
            reasons.append(f"price_below_min:${P:.2f}<${self.cfg.min_price:.2f}")
            failed = True

        # Estimate monthly_sold from BSR if badge is missing (applies to ~70% of products)
        effective_monthly = snap.monthly_sold
        if effective_monthly is None or snap.monthly_sold_missing:
            if snap.sales_rank and snap.sales_rank > 0:
                effective_monthly = _estimate_monthly_from_bsr(snap.sales_rank)
                reasons.append(f"monthly_sold_estimated_from_bsr:{snap.sales_rank}")
            else:
                reasons.append("missing:monthly_sold_and_bsr")
                failed = True

        if effective_monthly is not None and effective_monthly < self.cfg.min_monthly_sold:
            reasons.append(f"low_monthly_sold:{effective_monthly}<{self.cfg.min_monthly_sold}")
            failed = True

        if snap.bb_avg_90 is not None:
            threshold = snap.bb_avg_90 * self.cfg.max_price_inflation
            if P > threshold:
                reasons.append(f"price_inflated:${P:.2f}>{threshold:.2f} (1.15×avg90)")
                failed = True
        # If bb_avg_90 is missing, skip the inflation check rather than hard-fail

        if snap.bb_low_90 is not None:
            min_low = P * self.cfg.min_bb_low_ratio
            if snap.bb_low_90 < min_low:
                reasons.append(f"price_unstable:low90=${snap.bb_low_90:.2f}<${min_low:.2f} (0.80×P)")
                failed = True
        # If bb_low_90 is missing, skip the stability check rather than hard-fail

        if snap.amazon_bb_share_90 is not None:
            if snap.amazon_bb_share_90 > self.cfg.max_amazon_bb_share:
                reasons.append(f"amazon_bb_dominant:{snap.amazon_bb_share_90:.0%}>{self.cfg.max_amazon_bb_share:.0%}")
                failed = True
        else:
            reasons.append("missing:amazon_bb_share_90")
            failed = True

        # Excluded list checks
        cat_lower = snap.category.lower()
        brand_lower = snap.brand.lower()
        for excl in self.cfg.excluded_categories:
            if excl.lower() in cat_lower:
                reasons.append(f"excluded_category:{snap.category}")
                failed = True
                break
        for excl in self.cfg.excluded_brands:
            if excl.lower() == brand_lower:
                reasons.append(f"excluded_brand:{snap.brand}")
                failed = True
                break

        return failed

    def _stage2(self, snap: AsinSnapshot, reasons: list[str]) -> bool:
        failed = False

        if snap.competitive_fba is None:
            reasons.append("missing:competitive_fba")
            failed = True
        elif snap.competitive_fba > self.cfg.max_competitive_fba:
            reasons.append(f"too_competitive:{snap.competitive_fba}>{self.cfg.max_competitive_fba}")
            failed = True

        if snap.fba_offers is not None and snap.fba_offers_30d_ago is not None:
            if snap.fba_offers_30d_ago > 0:
                growth = Decimal(str(snap.fba_offers - snap.fba_offers_30d_ago)) / Decimal(str(snap.fba_offers_30d_ago))
                if growth > self.cfg.max_fba_offer_growth_30d:
                    reasons.append(f"fba_offer_growth:{growth:.0%}>{self.cfg.max_fba_offer_growth_30d:.0%}")
                    failed = True

        return failed

    def _is_buy(self, snap: AsinSnapshot, max_cogs: Decimal, my_30d: Optional[Decimal]) -> bool:
        cost = snap.supplier_cost
        if cost is None or cost > max_cogs:
            return False
        if my_30d is None or my_30d <= 0:
            return False
        if snap.case_pack and snap.case_pack > 2 * float(my_30d):
            return False
        return True
