# Financial Methodology

**Last updated:** 2026-11-25  
**Status:** Part 1 — engine implemented, golden tests passing.

---

## Decimal Arithmetic

All monetary calculations use Python's `decimal.Decimal`, not binary floats.
Intermediate values are kept at full precision. Final display values are rounded to
2 decimal places (cents) using `ROUND_HALF_UP`.

---

## Terminology

| Term | Definition |
|------|-----------|
| **Revenue** | Gross selling price charged to customer |
| **Net revenue** | Revenue minus expected return refunds |
| **Pre-ad contribution** | Revenue − referral fee − fulfillment fees − return loss − landed cost − other variable expense |
| **Contribution** | Pre-ad contribution − advertising spend per unit |
| **Contribution margin** | Contribution ÷ selling price |
| **Operating profit** | Contribution − fixed costs per unit (requires volume) |
| **Cash flow** | Distinct from contribution: accounts for timing, disbursement lag, and committed inventory |

**Contribution before fixed costs is not net business profit.**

---

## Fee Calculations

```
referral_fee        = selling_price × referral_fee_rate
fba_fulfillment_fee = per-unit fee (from FBA fee schedule / Keepa fbaFees)
storage_fee         = monthly per-unit allocation
inbound_shipping    = per-unit allocation from supplier to Amazon FC
return_loss         = return_rate × (return_refund_fraction × selling_price + return_processing_fee)
```

---

## Advertising Modes (mutually exclusive)

### Direct TACoS Mode
```
advertising_spend_per_unit = tacos_rate × selling_price
```
TACoS is supplied directly as a fraction of total revenue.

### Derived Mode (CPC / CVR / attributed share)
```
CPA                        = cpc ÷ conversion_rate
advertising_spend_per_unit = CPA × advertising_attributed_sales_share
```
If `conversion_rate = 0`, spend is set to 0 with a warning (not an error).

---

## Break-Even Outputs

### Maximum affordable landed cost
```
break_even_landed_cost = selling_price − all_fees − advertising_spend − other_variable_expense
```
Returned as `None` if the formula produces a negative value.

### Break-even CPC (derived mode only)
```
break_even_cpc = pre_ad_contribution × conversion_rate ÷ advertising_attributed_sales_share
```
Returned as `None` with a reason string if:
- `conversion_rate = 0`
- `advertising_attributed_sales_share = 0`
- `pre_ad_contribution ≤ 0`

A negative break-even CPC is **not a usable business threshold** — it means the product
cannot break even regardless of advertising spend.

---

## Scenarios

| ID | Label | Transformation |
|----|-------|---------------|
| A | Base case | No change |
| B | Pessimistic | Price −15%, TACoS +5pp (or CPC +20%), return rate +5pp |
| C | Optimistic | Price +10%, TACoS −3pp (or CPC −15%), return rate −3pp |
| D | Zero sales | Selling price set to 0, demand set to 0 |
| E | Zero liquidation | Same unit economics; cash-flow simulation uses liquidation_recovery=0 |

---

## Financial Gates

| Rule | State | Trigger |
|------|-------|---------|
| R0 | INVALID_INPUT | Selling price ≤ 0 or other invalid input |
| R1 | REJECT | Contribution margin < `minimum_contribution_margin` (10%) |
| R1 | WARN | Contribution margin < `target_contribution_margin` (20%) |
| R2 | REJECT | Contribution < 0 |
| R3 | REJECT | Pre-ad contribution < 0 |
| W1 | WARN | Return rate ≥ 15% |
| W2 | WARN | TACoS ≥ 20% (direct mode) |
| B1 | BLOCKED_UNCONFIGURED | `max_launch_capital` not set |
| B2 | BLOCKED_UNCONFIGURED | `max_adverse_scenario_loss` not set |
| B3 | BLOCKED_UNCONFIGURED | `validation_loss_budget` not set |

Gate state priority: `INVALID_INPUT` > `REJECT` > `BLOCKED_UNCONFIGURED` > `WARN` > `PASS`.

---

## Cash-Flow Simulation

Weekly state machine tracking 8 inventory stages:
`PRODUCTION → IN_TRANSIT → AT_AMAZON → AVAILABLE → SOLD / RETURNED / LIQUIDATED / WRITTEN_OFF`

Invariants enforced:
1. Inventory cannot go negative at any stage.
2. Cash movements reconcile exactly.
3. A unit cannot be sold twice.
4. Fees netted in contribution are not deducted again.
5. Advertising is embedded in contribution; not double-counted.
6. Return losses are not double-counted.
7. Positive contribution does not hide a cash shortfall.

Amazon disbursement lag: configurable (default 2 weeks).
Reserve requirement: `cash_reserve_rate × cash_on_hand` (default 20%).
