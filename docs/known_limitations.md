# Known Limitations

**Last updated:** 2026-11-25  
**Status:** Part 1 offline phases complete. Live data collection not yet started.

---

## 1. No Profitability Claims

This software does not predict, guarantee, or imply that any product will sell
profitably on Amazon. Financial calculations are estimates based on configurable
assumptions. All results are hypothetical.

---

## 2. Live Data Collection Not Yet Started

Keepa API credentials have not been configured. All results to date are based on
synthetic fixtures. The following are unknown until live feasibility (Milestone 0) runs:

- Actual `monthlySold` badge coverage rate
- Actual Product Finder coverage vs. real opportunities
- Actual fee field accuracy vs. Amazon Revenue Calculator
- Actual token consumption per workflow
- Keepa product data availability for target categories

---

## 3. Part 2 Deferred

Opportunity scoring, niche construction, entrant success estimation, and demand
lower bounds are intentionally not implemented. They depend on:

- Empirical fill-rate measurements from live Keepa data
- Validated methodology from manual research
- At least 14 days of live observation (Milestone 1)

Do not treat Part 1 outputs as investment recommendations.

---

## 4. Database Requires Live PostgreSQL for Integration Tests

Unit tests (102) run fully offline. Integration tests require a running
PostgreSQL instance. Docker Compose provides one; Docker Desktop requires a
reboot to activate on this machine (Windows feature changes staged, not yet applied).

---

## 5. Docker Desktop Not Yet Running

Docker Desktop was installed but requires:
- A reboot to apply staged Windows feature changes (WSL/Virtual Machine Platform)
- Possibly BIOS/UEFI CPU virtualization enablement

Until Docker is running, use the portable PostgreSQL at `.tools/postgresql/pgsql/`.

---

## 6. 14-Day Operational Acceptance Not Yet Started

Milestone 1 requires 14 consecutive days of unattended scheduled operation.
This cannot be claimed until it has actually occurred.

---

## 7. POE Schema Unknown

Product Opportunity Explorer CSV column names are not stable across Amazon
UI updates. The importer inspects actual columns at import time. Exact column
names are only known once the account has access and exports are obtained.

---

## 8. Keepa Licensing: Raw Payload Storage Disabled

Raw Keepa API response storage is disabled by default (`STORE_RAW_PAYLOADS=false`).
The applicable Keepa terms (researched 2026-08-27 version) require deletion of
stored raw data within 60 days of subscription termination. Legal confirmation
is recommended before enabling permanent raw payload storage.
See `docs/security.md` for the full licensing summary.

---

## 9. Financial Assumptions Are Hypothetical Until Verified

No supplier quotes or actual Amazon invoices have been entered. All landed-cost
figures in the Financial Calculator are user-entered estimates. The `is_actual`
flag on `FinancialAssumptionSet` distinguishes hypothetical from verified inputs.
