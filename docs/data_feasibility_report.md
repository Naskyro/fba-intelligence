# Keepa Data Feasibility Report

**Status:** DRAFT — Live data collection not yet started.  
**Last updated:** 2026-11-25  
All sections marked [BLOCKED] require live API credentials and an approved token budget.

---

## 1. Environment

| Item | Status |
|------|--------|
| Keepa API key | Not configured |
| Live mode | Disabled |
| Approved token budget | Not yet approved |
| Offline parser validation | ✅ Passed (synthetic fixtures) |
| Timestamp conversion | ✅ Verified |

---

## 2. Offline Validation Results

Synthetic fixture tests (all passing):
- 3 synthetic products parsed successfully
- Sentinel `-1` correctly interpreted as missing (not zero)
- Variation parents (productType=5) correctly identified
- Monthly-sold missing vs. present correctly distinguished
- OOS periods in price history correctly preserved
- Snapshot hashes are deterministic and differ across products

---

## 3. Live Feasibility Results (BLOCKED)

### 3.1 Smoke Test (25 tokens)
> [BLOCKED] — requires KEEPA_API_KEY, KEEPA_LIVE_MODE=true, KEEPA_TOKEN_BUDGET=25

### 3.2 Category Discovery (75 tokens)
> [BLOCKED]

### 3.3 Product Finder Sampling (500 tokens)
> [BLOCKED]

### 3.4 Product Detail Retrieval (1,800 tokens)
> [BLOCKED]

### 3.5 Fee Benchmark (300 tokens)
> [BLOCKED]

---

## 4. Data Quality Measurements (BLOCKED)

The following measurements are required before Milestone 0 can be declared complete:

| Metric | Target | Measured | Status |
|--------|--------|----------|--------|
| `monthlySold` badge coverage | Measure; do not assume | — | BLOCKED |
| Fee field fill rate | ≥ 70% (tentative) | — | BLOCKED |
| Dimension/weight fill rate | ≥ 70% (tentative) | — | BLOCKED |
| Product Finder recall vs. catalog presence | Separate metrics | — | BLOCKED |
| Token consumption per workflow step | Measured | — | BLOCKED |
| Response size distribution | Measured | — | BLOCKED |

---

## 5. Fee Benchmark (BLOCKED)

Comparison of Keepa `fbaFees.pickAndPackFee` vs. Amazon Revenue Calculator
outputs is blocked until live credentials are available.

---

## 6. Licensing Summary

Researched terms dated 2026-08-27 (source: keepa.com/cdn/terms/2026-08-27-terms.txt):

- **Permitted:** storage, reproduction, and processing of API data solely for the
  user's own internal business purposes during the subscription term.
- **Permitted:** internal ML/analytics for the user's own purposes.
- **Prohibited:** redistribution, sublicensing, sharing with third parties, or
  building a competing data product.
- **On termination:** stored raw data must be deleted within 60 days. Derived
  analyses/reports may be retained if they no longer substantially reproduce
  the source data and are not used as a current data source.
- **Third-party AI:** sending raw response data to external AI services without
  Keepa's written consent appears to fall under the redistribution prohibition.

**Conservative policy implemented:** `STORE_RAW_PAYLOADS=false` by default.
Obtain written confirmation from Keepa or legal counsel before enabling.

---

## 7. Go / No-Go Recommendation

> **Deferred.** This recommendation cannot be made until the live feasibility
> stages (Sections 3–5) have been completed with real API data.
