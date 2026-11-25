# FBA Intelligence — Part 1 Implementation Plan

**Status:** Draft for external review  
**Date:** 2026-11-25  
**Purpose:** Implementation response and technical plan for Part 1 of the private FBA Intelligence system.

This document is written as a self-contained briefing for review by another AI system or human technical reviewer. It does not claim that any live marketplace tests have already been performed. No paid API requests have been made.

---

## 1. Project understanding

The objective is to build a private, single-user decision-support system for an Amazon FBA business.

Part 1 should establish three reliable foundations:

1. **Evidence foundation**  
   Determine what Keepa and Amazon Product Opportunity Explorer can actually provide, at what cost, with what missingness, freshness, licensing constraints and operational limitations.

2. **Data foundation**  
   Collect marketplace observations in a point-in-time, provenance-aware PostgreSQL database without fabricating missing values or rewriting history.

3. **Financial foundation**  
   Evaluate unit economics, capital requirements, inventory exposure, scenario losses and financial rejection rules independently of marketplace predictions.

The system should help eliminate weak opportunities and prioritize manual research. It must not claim to guarantee product sales or profitability. It must not automatically purchase inventory, modify Amazon listings, change prices, spend advertising money or expose a public SaaS product.

Opportunity scoring, statistical niche construction and predictive modeling should remain deferred until Part 2, after real data availability has been measured.

---

## 2. Proposed architecture

A modular monolith is appropriate. Microservices are unnecessary.

```text
                        ┌─────────────────────┐
                        │ Streamlit dashboard │
                        └──────────┬──────────┘
                                   │
                        ┌──────────▼──────────┐
                        │ Application services │
                        │ finance / research / │
                        │ health / discovery   │
                        └──────────┬──────────┘
                                   │
┌──────────────┐        ┌──────────▼──────────┐        ┌────────────┐
│ APScheduler  ├───────►│ Ingestion services  ├───────►│ PostgreSQL │
│ worker       │        │ normalization       │        │ database   │
└──────┬───────┘        └──────────┬──────────┘        └────────────┘
       │                           │
       │                ┌──────────▼──────────┐
       │                │ Provider interface  │
       │                └──────────┬──────────┘
       │                           │
       │                     ┌─────▼─────┐
       └────────────────────►│ Keepa API │
                             └───────────┘

Manual, authorized POE CSV exports ─────► importer ─────► database
```

Important architectural choices:

- Separate dashboard presentation from business logic.
- Use one Python package with explicit internal module boundaries.
- Use a provider interface so Keepa can be supplemented or replaced without rewriting the application.
- Use append-only observations rather than a complex full bitemporal database.
- Run a separate scheduler/worker process using the same codebase. This is process separation, not a microservice architecture.
- Use APScheduler inside Docker initially, with database-backed coordination or advisory locking to prevent duplicate workers.
- Omit machine learning, scoring and forecasting code entirely in Part 1.

---

## 3. Proposed repository structure

```text
fba-intelligence/
    app/
        dashboard/
            streamlit_app.py
            pages/
                1_system_health.py
                2_data_explorer.py
                3_financial_calculator.py
                4_financial_stress_tests.py
                5_watchlist_research.py
            components/
        core/
            finance/
                assumptions.py
                unit_economics.py
                scenarios.py
                gates.py
                cashflow.py
                fees.py
            ingestion/
                service.py
                budgets.py
                lifecycle.py
                scheduling.py
            discovery/
                service.py
                poe_import.py
            normalization/
                keepa_product.py
                series.py
                categories.py
                families.py
            validation/
                keepa.py
                quality.py
                schemas.py
            sourcing/
                suppliers.py
                quotes.py
        providers/
            base.py
            keepa/
                client.py
                parser.py
                rate_limiter.py
                token_accounting.py
            amazon_poe/
                manual_import.py
        database/
            session.py
            models.py
            repositories/
        jobs/
            worker.py
            discover.py
            refresh_products.py
            refresh_shortlist.py
            retention.py
            backup.py
        config/
            settings.py
            logging.py
    migrations/
        versions/
    scripts/
        feasibility/
            probe_keepa.py
            analyze_feasibility.py
            compare_fee_benchmark.py
            inspect_poe_export.py
        database/
            backup.py
            restore.py
    tests/
        unit/
        integration/
        fixtures/
            keepa/
            finance/
            poe/
    docs/
    docker-compose.yml
    pyproject.toml
    .env.example
    README.md
```

Recommended adjustments to the original outline:

1. **Do not create `core/scoring` in Part 1.** Even an empty scoring module invites premature coupling. Part 2 can introduce it deliberately.
2. **Use executable feasibility scripts rather than relying primarily on notebooks.** Scripts are more reproducible, testable and budget-controlled.
3. **Model Amazon Product Opportunity Explorer initially as a manual-import provider, not an API provider.** No scraping or browser automation.
4. **Store raw response artifacts outside Git and outside test fixtures.** Real marketplace data must never be committed.

---

## 4. Required credentials

Only the following credentials should be needed in Part 1:

| Credential | Purpose | Required? |
|---|---|---:|
| `KEEPA_API_KEY` | Keepa API requests | Yes, for live Milestone 0 |
| `DATABASE_URL` | PostgreSQL connection | Yes |
| `POSTGRES_PASSWORD` | Local Docker PostgreSQL | Yes |
| `BACKUP_ENCRYPTION_KEY` or equivalent | Optional encrypted backups | Later |
| Streamlit/reverse-proxy credential | Private remote access | Later, if deployed to a VPS |

Not required in Part 1:

- Amazon SP-API credentials.
- Amazon Seller Central programmatic credentials.
- Supplier website credentials.
- Advertising API credentials.
- Public application authentication infrastructure.

Amazon Product Opportunity Explorer data should enter only through manually downloaded, authorized exports.

Credentials must be supplied through environment variables or a local `.env` file ignored by Git. They must not be pasted into source code, test fixtures, reports or chat.

Important implementation detail: Keepa accepts the API key as a query parameter. URLs containing that key must never be written to logs, exception messages, dashboard errors or stored request records. The provider client needs centralized URL redaction.

---

## 5. Required subscriptions

### Keepa API subscription

A Keepa API subscription is required for live feasibility testing.

The official documentation confirms:

- token generation is measured per minute;
- unused tokens expire after 60 minutes;
- product requests cost at least 1 token per product;
- Product Finder costs 10 tokens plus 1 token per 100 returned ASINs;
- rating, Buy Box, stock, historical-variation and offer data can increase costs.

The current official pricing page did not expose machine-readable prices in an unauthenticated retrieval, so the exact subscription price must be verified in the Keepa account/checkout flow before purchase.

Recent third-party pricing captures list an entry API tier around **€49/month for 20 tokens/minute**, but that should be treated only as a planning placeholder until verified in the official checkout.

A Keepa Pro web subscription should not be necessary merely to use the API.

### Amazon Professional selling account

Product Opportunity Explorer access generally requires a Professional selling account. Amazon publicly lists the Professional plan at **$39.99/month**. This account may be needed for the eventual FBA business independent of this software.

### Infrastructure

- Local development: no additional subscription if using the existing machine.
- Optional small VPS later: approximately **$5–$15/month** depending on provider, storage and backups.
- Backup storage: likely negligible locally; possibly **$0–$5/month** for small offsite backups.

---

## 6. Initial data-feasibility plan

Milestone 0 should be implemented as budget-controlled, repeatable scripts with explicit dry-run and live modes.

### Stage 0 — Offline validation, zero token cost

Before live requests:

- codify endpoint parameters from the official documentation;
- create synthetic fixture responses clearly labeled as synthetic;
- test Keepa timestamp conversion using the documented offset:

  ```text
  Unix seconds = (keepaTime + 21,564,000) × 60
  ```

- implement parsers for history arrays, missing values and sentinel values;
- verify that no credentials appear in logs or generated files;
- produce a template `docs/data_feasibility_report.md` marking live tests as blocked.

### Stage 1 — Controlled API smoke test

After credentials and an approved budget are available:

- request one known ASIN with minimal options;
- capture status, latency, response size, `tokensConsumed`, `tokensLeft`, `refillRate` and errors;
- test batching behavior on a small batch;
- verify missing-ASIN behavior and token consumption.

Suggested initial smoke-test cap: **25 tokens**.

### Stage 2 — Category discovery and manual review

Use Keepa category search/lookup for seed concepts such as:

- home organization;
- drawer organization;
- closet organization;
- desk organization;
- cable management;
- packing cubes;
- travel organizer;
- non-consumable pet accessories.

Then manually review the candidate category tree before sampling. Category labels cannot be assumed to correspond to customer-need niches.

Suggested cap: **75 tokens**.

### Stage 3 — Stratified sample construction

Initial target:

```text
5 categories × 3 rank strata × approximately 20 families = 300 families
```

Important methodological adjustments:

1. Rank boundaries must be non-overlapping. Proposed bands:
   - rank `< 1,000`
   - `1,000 <= rank < 20,000`
   - `20,000 <= rank <= 200,000`

2. Keepa's relevant filter is effectively the current `SALES` value associated with its sales-rank reference category. It should not automatically be called a “root-category rank” until the category-reference semantics are measured.

3. Product Finder results are ASINs, not clean product families. Family reconstruction requires parent ASINs, variation data and historical parent relationships.

4. Because monthly-sold badges are variation-specific, deduplicating too aggressively could destroy exactly the data being measured.

5. Product Finder defaults may exclude stale products unless update-related filters are considered. This affects coverage.

The sample should be treated as diagnostic rather than statistically representative. For each category/rank cell, report exact counts and uncertainty intervals. Twenty observations per cell are not enough for precise cell-level conclusions.

### Stage 4 — Detailed product retrieval

For sampled ASINs, measure:

- scalar field fill rates;
- product-type distribution;
- parent/child coverage;
- listing and tracking dates;
- category hierarchy availability;
- package dimensions and weight;
- fee fields;
- sales-rank histories;
- monthly-sold badge coverage and freshness;
- review and rating freshness;
- Amazon seller presence and availability;
- hazardous-material, battery and return-rate flags;
- historical variation relationships.

Use a staged option design so the marginal cost of each option can be measured:

- rating history;
- Buy Box data;
- stock data;
- historical variations;
- offer-level data.

Offer-level data should be collected only for a small subset during feasibility because it is substantially more expensive.

### Stage 5 — Product Opportunity Explorer comparison

If authorized POE exports are provided:

- inspect actual CSV schemas without assuming stable columns;
- record marketplace, export date and displayed aggregation period;
- extract niche identifiers, search terms and top-clicked products;
- test whether those products exist in Keepa using product requests;
- separately test whether realistic Product Finder queries recover them.

These are two different measurements:

1. **Keepa catalog presence** — can the product object be retrieved?
2. **Product Finder findability** — does a realistic discovery query surface it?

The proposed 70% target should apply to a clearly defined one of these, or both should be reported separately.

### Stage 6 — Fee benchmark

For approximately 20 representative ASINs:

- extract Keepa referral percentage, dimensions, weight and `fbaFees.pickAndPackFee`;
- compare against manually entered Amazon Revenue Calculator results;
- separate referral fees, fulfillment fees, surcharges and price-dependent components;
- investigate size tier, dimensional weight and fee-effective-date differences before applying corrections.

Keepa's documented `fbaFees` example exposes `pickAndPackFee`. It should not initially be treated as identical to every “fulfillment fee” total displayed by Amazon.

### Live feasibility budget

Recommended initial hard cap: **3,000 tokens**, subdivided approximately as:

| Activity | Planning cap |
|---|---:|
| Smoke tests | 25 |
| Category mapping | 75 |
| Product Finder sampling | 500 |
| Product details and option matrix | 1,800 |
| POE recovery tests | 300 |
| Offer-level subset | 200 |
| Reserve / repeats | 100 |
| **Total** | **3,000** |

This is a planning cap, not a measured cost. On a 20-token/minute plan, 3,000 tokens represent about 150 minutes of token generation, so scripts must pace themselves rather than assuming the entire amount is available in one burst.

---

## 7. Database implementation plan

Use PostgreSQL, SQLAlchemy 2.x and Alembic migrations. Exact versions should be pinned in Docker Compose.

### Core design principles

- Use typed relational columns for frequently queried fields.
- Use JSONB only for genuinely variable or experimental attributes.
- Use append-only observations.
- Never overwrite an older observation merely because a provider revises a value.
- Preserve:
  - event time;
  - provider update time;
  - ingestion time;
  - source;
  - data classification;
  - ingest run;
  - configuration version.
- Treat ingestion time as “knowledge time.” A historical backfill ingested today must not appear available to a simulated decision made last month.
- Deduplicate repeated historical points while retaining genuine revisions as new versions.

### Proposed table groups

#### Provenance and operations

- `source`
- `config_version`
- `ingest_run`
- `provider_request` — recommended addition for endpoint-level cost, latency and status
- `job_execution` — recommended addition for scheduler health
- `raw_payload`
- `field_availability`

`raw_payload` should exist but be disabled by default:

```text
STORE_RAW_PAYLOADS=false
```

Rationale: Keepa licensing and post-termination deletion requirements need explicit treatment before permanent raw storage is enabled.

#### Product catalog

- `product`
- `product_snapshot`
- `history_point`
- `product_family`
- `family_membership`
- `brand`
- `brand_alias`
- `brand_observation`

The product table can contain convenient current-state fields, but authoritative history belongs in snapshots/history points.

#### Discovery

- `discovery_query`
- `discovery_result`

Queries should store normalized query JSON, a deterministic query hash, provider parameters, estimated cost, actual cost and result count.

#### Niche foundations

- `niche`
- `niche_definition`
- `niche_membership`
- `poe_import`
- `poe_metric`

For Part 1, these represent imported Amazon POE niches and manually defined research groupings only. They must not imply that final Part 2 customer-need niches have already been validated.

`poe_metric` should probably use a long-format schema because POE export columns may change.

#### Finance

- `financial_assumption_set`
- `financial_scenario`
- `financial_result`
- `fee_estimate`
- `tariff_rule`
- `supplier`
- `supplier_quote`
- `capital_budget`
- `cash_flow_period`

Recommended addition: `cash_flow_simulation`, so each weekly row in `cash_flow_period` belongs to a versioned simulation run.

#### Research

- `candidate`
- `checklist_item`
- `decision`
- `watchlist`
- `research_note` — recommended addition rather than overloading decisions or candidates

### Retention enforcement

The database should include explicit retention metadata and a retention job, especially for raw payloads. Backup lifecycle must also be compatible with licensing obligations.

---

## 8. Financial engine implementation plan

The financial engine can be built before live marketplace access because it is independent and fixture-driven.

### Calculation design

- Use `decimal.Decimal`, not binary floats, for money and rates.
- Keep internal calculations high precision.
- Round display outputs explicitly, normally to cents with documented rounding.
- Use immutable input models.
- Return structured validity states rather than displaying `NaN`, infinity or meaningless negative thresholds as valid.
- Version every assumption set and result.

### Advertising assumptions

The engine should support mutually exclusive modes:

1. **Direct TACoS mode** — TACoS is supplied directly as a percentage of revenue.
2. **Derived advertising mode** — TACoS is derived from CPC, CVR and advertising-attributed sales share.

The golden examples are consistent, but they are independent fixtures. In particular, the mature 12% TACoS example and the 80% advertising-share example must not silently be combined.

### Landed cost

Implement itemized components:

- manufacturing;
- customization;
- packaging;
- freight;
- duties;
- tariffs;
- customs brokerage;
- inspection;
- preparation;
- labeling;
- domestic transportation;
- other landed expenses.

Each component should have a classification, source, verification status and effective date. Landed-cost components and other variable expenses should come from distinct categories so the same expense cannot be counted twice.

### Unit economics

Implement the specified formulas, with explicit handling for:

- zero conversion rate;
- zero selling price;
- zero or negative pre-advertising contribution;
- negative contribution;
- impossible or undefined break-even thresholds;
- rates outside valid ranges;
- price-dependent fee schedules.

A negative calculated “break-even CPC” is not a usable business threshold; it should be reported as undefined/not meaningful with the underlying reason.

### Scenario engine

Scenarios A–E should be pure transformations over versioned assumptions.

Each scenario needs explicit configuration for:

- price;
- landed cost;
- CPC;
- CVR;
- advertising share or TACoS;
- return-loss treatment;
- demand/volume;
- freight profile;
- fixed expenses;
- inventory quantity;
- sell-through;
- liquidation recovery.

### Financial gates

The gate evaluator should return structured outcomes:

```text
PASS
WARN
REJECT
BLOCKED_UNCONFIGURED
INVALID_INPUT
```

with machine-readable rule IDs such as `R1`, `W3`, and human-readable explanations.

Missing budgets must produce `BLOCKED_UNCONFIGURED`, never an implicit unlimited budget.

### Cash-flow simulation

Use a weekly state/ledger model tracking at least:

- cash;
- committed supplier payments;
- inventory in production;
- inventory in transit;
- inventory at Amazon/check-in;
- inventory available;
- units sold;
- units returned;
- units liquidated;
- units written off;
- Amazon disbursement lag;
- reserve withholding;
- accrued revenue versus received cash.

Important invariants:

- inventory cannot become negative;
- cash movements reconcile exactly;
- a unit cannot be sold twice;
- fees netted from disbursements cannot be deducted again;
- advertising cannot be deducted both as a unit-economic expense and again as separate cash spend unless deliberately modeled that way;
- return losses cannot be counted both as a revenue allowance and as detailed return cash flows.

---

## 9. Testing strategy

### Offline-first testing

Most tests must run without a Keepa subscription.

### Keepa parser tests

Use synthetic fixtures based strictly on documentation. Test:

- Keepa timestamp conversion;
- price-history arrays;
- shipping-price triplets;
- `-1` price sentinel meaning no offer;
- sales-rank reference sentinels `-1` and `-2`;
- monthly-sold missing versus zero;
- variation-specific monthly-sold values;
- review-history parsing;
- parent-ASIN history;
- missing fields;
- unexpected extra fields;
- malformed history lengths;
- revised historical observations.

Do not globally convert zero to null.

### Provider and scheduler tests

Using mocked HTTP responses:

- timeout behavior;
- transient retry behavior;
- no blind retry of expensive non-idempotent queries;
- HTTP error handling;
- token accounting;
- negative token balances;
- rate-limit backoff;
- partial batch failures;
- duplicate ingestion prevention;
- interrupted-job recovery;
- scheduler catch-up behavior.

Live tests should be separately marked, disabled by default and require both credentials and an explicit budget flag.

### Database tests

Against a real PostgreSQL instance:

- Alembic migration upgrade/downgrade;
- primary and foreign keys;
- idempotent ingestion;
- duplicate prevention;
- as-of/point-in-time behavior;
- revision preservation;
- raw-payload retention controls;
- backup and restoration.

### Financial tests

- every golden example;
- monotonicity properties using Hypothesis:
  - higher landed cost cannot increase contribution;
  - higher CPC cannot increase contribution in derived mode;
  - higher return loss cannot increase contribution;
  - higher fulfillment cost cannot increase contribution;
- inventory conservation;
- cash conservation;
- no double-counted advertising or returns;
- zero denominators;
- unconfigured budget behavior;
- warning/rejection rule behavior;
- launch versus mature assumption separation.

### Security tests

- `.env` and backup files are ignored by Git;
- no real credentials in fixtures;
- provider logs redact API keys;
- request logs do not store complete credential-bearing URLs;
- dashboard exceptions do not expose secrets.

---

## 10. Security strategy

Recommended controls:

1. `.env.example` contains variable names only.
2. `.env`, backups, raw exports and real API artifacts are Git-ignored.
3. Add secret scanning with `gitleaks` or `detect-secrets`.
4. Bind Streamlit to `127.0.0.1` locally.
5. Do not expose PostgreSQL outside the Docker network.
6. For VPS access, prefer Tailscale or SSH tunneling. If HTTP exposure is unavoidable, use a reverse proxy with strong authentication and HTTPS.
7. Treat Streamlit as a private dashboard framework, not a hardened multi-tenant authentication system.
8. Use least-privilege database roles:
   - migration role;
   - application read/write role;
   - optional read-only reporting role.
9. Keep structured logs with credential redaction and rotation.
10. Test backup restoration, not merely backup creation.
11. Do not send real marketplace data to external AI services by default.

Because the implementation assistant is itself an AI system, real raw marketplace responses should remain local artifacts. The assistant should inspect only schemas, synthetic fixtures, code and aggregated/redacted diagnostics unless the user explicitly authorizes otherwise.

---

## 11. Estimated operating costs

These are planning estimates, not observed measurements.

### Token-consumption planning envelope

| Workload | Rough planning consumption |
|---|---:|
| One-time feasibility test | 2,000–4,000 tokens |
| Initial operation: approximately 1,000 tracked ASINs, moderate discovery, approximately 100 shortlisted products | 20,000–60,000 tokens/month |
| Expanded operation: approximately 5,000 tracked ASINs, more shortlist refreshes, selective offer data | 80,000–200,000 tokens/month |

For comparison, a 20-token/minute plan theoretically generates:

```text
20 × 60 × 24 × 31 = 892,800 tokens in a 31-day month
```

Even the expanded planning envelope would probably remain below 25% of that capacity. However, offer-level retrieval, rating history, Buy Box options and oversized Product Finder result sets can change this materially. Milestone 0 must replace these planning numbers with observed consumption.

### Monthly fixed-cost estimate

| Item | Planning cost |
|---|---:|
| Keepa entry API plan | unverified; third-party captures suggest approximately €49/month |
| Amazon Professional seller account | $39.99/month |
| Small VPS, later | approximately $5–15/month |
| Backup storage | approximately $0–5/month |
| Local deployment | no hosting cost |

This excludes inventory, freight, Amazon selling fees, advertising and other business operating expenses.

---

## 12. Technical risks and challenges

### Keepa data risks

1. `monthlySold` is sparse, bracketed and variation-specific.
2. Keepa does not represent every Amazon product.
3. Product Finder results may be biased or incomplete.
4. Parent/child relationships are difficult, and historical parent tracking only began relatively recently.
5. Sales-rank category references can change over time.
6. Product type affects what data is accessible.
7. Keepa fee fields may not mean exactly what Amazon Revenue Calculator displays.
8. Full-history responses may be large; storage estimates must be measured.

### Statistical risks

1. Twenty observations per category/rank cell produce imprecise cell-level fill-rate estimates.
2. Products clustered in families violate simple independence assumptions.
3. Category rank strata are operational sampling buckets, not comparable demand measures across categories.
4. Product Finder coverage is not evidence that a product-opportunity methodology works.

### Licensing risks

The current Keepa terms reviewed, version dated August 27, 2026, state in substance that:

- API data may be stored, reproduced and processed solely for the user's own internal business purposes during the contract;
- internal machine-learning use is permitted for the user's own purposes;
- redistribution or making data available to third parties is prohibited;
- after termination, stored raw data must be deleted within 60 days;
- derived records may be retained for internal documentation/record-keeping if they no longer substantially reproduce the supplied data and are not used as a current data source.

This is not legal advice. Written confirmation from Keepa or legal counsel may be appropriate. Architecturally, the safer assumption is that **permanent raw-data retention is not permitted** and retention/deletion enforcement should be built from the beginning.

### Operational risks

1. The 14-day unattended acceptance criterion requires a machine that stays awake or deployment to a VPS.
2. On a desktop, sleep, reboots and Docker shutdowns can interrupt scheduled jobs.
3. Missed jobs must not trigger an uncontrolled expensive catch-up storm.
4. POE exports are manual and their schemas may change.
5. Streamlit needs additional protection before exposure to a network.

### Current environment blocker

The initial Windows environment did not have:

- a working Python installation;
- a Git executable;
- a Docker executable;
- an installed WSL distribution.

These prerequisites must be installed and verified before implementation can be fully tested.

---

## 13. Requirements that should be challenged or clarified

1. **Milestone numbering skips Milestone 2.** Preserve the numbering if intentional, but define whether financial engineering is Milestone 2 or intentionally Milestone 3.
2. **“Root-category sales rank” may be imprecise.** Keepa exposes sales ranks relative to a referenced category. The reference category must be measured and versioned rather than assumed to be the root category.
3. **The stated rank bands overlap at 20,000.** They should be made non-overlapping.
4. **“300 product families” is harder than it sounds.** Product Finder returns ASINs. Parent/child reconstruction is itself a feasibility question.
5. **The 70% Product Finder recovery target needs a precise denominator and query definition.** Catalog presence and discovery-query recall should be separate metrics.
6. **The $0.10 fee target may be too strict if fee definitions differ.** It is reasonable only after mapping identical fee components, size tiers, effective dates and rounding rules.
7. **The monthly-sold coverage target cannot responsibly be fixed before measurement.** Coverage can be measured, but if most ASINs lack the badge, the correct response may be methodological redesign rather than threshold tuning.
8. **Full bitemporal database machinery is unnecessary.** Append-only observations with event/provider/ingestion timestamps provide the required point-in-time behavior with much less complexity.
9. **SciPy and Statsmodels should not be installed yet.** There is no justified Part 1 statistical modeling need beyond simple diagnostic intervals.
10. **Streamlit alone is not sufficient authentication for a VPS deployment.** Use private networking or a properly authenticated reverse proxy.

---

## 14. Questions that must be resolved

Immediate questions:

1. Is the modular-monolith architecture and repository structure approved?
2. Should development target **amazon.com / USD** initially?
3. Is installation of Python 3.12, Git, Docker Desktop and WSL2 prerequisites approved on the development machine?
4. Should operation be local-only initially, or should the system be designed immediately for a small VPS?
5. Is there already a Keepa API subscription and key?
6. Is there already a Professional Amazon Seller Central account with access to Product Opportunity Explorer?
7. Is a one-time live feasibility cap of **3,000 Keepa tokens** approved once credentials are available?
8. Should raw Keepa payload storage remain disabled by default until licensing is explicitly confirmed? Recommendation: yes.
9. Can the user manually provide:
   - approximately five POE niche exports;
   - Revenue Calculator outputs for approximately 20 selected ASINs?
10. What initial values should be used for:
    - validation-loss budget;
    - maximum launch capital;
    - maximum adverse-scenario loss;
    - cash reserve percentage;
    - maximum acceptable payback period?

    They can initially remain unconfigured, in which case the gates must display a blocked/unconfigured state.
11. Are aggregate, non-credential feasibility metrics allowed to appear in chat for debugging, or should the implementation assistant inspect only code and synthetic fixtures while leaving real-data reports strictly local?

---

## 15. Proposed implementation milestones

### Phase A — Repository and environment bootstrap

No paid API usage.

- install/verify development prerequisites;
- create repository skeleton;
- initialize Git;
- create Docker Compose configuration;
- configure linting/formatting;
- create `.env.example`;
- create initial documentation;
- implement offline test infrastructure.

### Phase B — Financial engine foundation

Can proceed independently of Milestone 0.

- assumption models;
- landed-cost engine;
- unit economics;
- advertising modes;
- golden tests;
- Hypothesis property tests;
- scenario transformations;
- financial gates.

### Phase C — Database foundation

- initial PostgreSQL schema;
- Alembic migration;
- provenance/config tables;
- product/history/family foundations;
- finance and research tables;
- ingestion-time query behavior;
- migration/constraint tests.

### Phase D — Offline feasibility tooling

- Keepa request builder;
- response parsers;
- token accounting;
- budget enforcement;
- synthetic fixtures;
- dry-run feasibility pipeline;
- report generator marking live results blocked.

### Phase E — Milestone 0 live feasibility

Only after credentials and explicit budget approval.

- controlled live probes;
- category mapping;
- sampling;
- fill-rate measurements;
- fee benchmark comparison;
- POE import schema inspection;
- licensing summary;
- final `docs/data_feasibility_report.md`;
- go/no-go recommendation.

### Phase F — Milestone 1 ingestion and monitoring

Only if Milestone 0 supports feasibility.

- production provider adapter;
- product discovery;
- scheduled ingestion;
- token budget enforcement;
- lifecycle tracking;
- System Health page;
- Data Explorer page.

### Phase G — Financial simulation and dashboard completion

- weekly cash-flow simulator;
- scenario comparison;
- Financial Calculator page;
- Financial Stress Tests page;
- Watchlist/Research page;
- assumption versioning.

### Phase H — Hardening and operational acceptance

- backup/restore verification;
- secret scanning;
- logging redaction tests;
- scheduler failure recovery;
- deployment documentation;
- 14 consecutive days of real scheduled operation.

Final Milestone 1 acceptance should not be claimed until the 14-day operational soak has actually occurred.

---

## 16. Recommended next step

Begin with **Phase A plus the offline portions of Phases B–D**:

- repository skeleton;
- environment setup;
- financial golden tests;
- initial database schema;
- offline Keepa parsers and feasibility scripts.

No live Keepa requests should be made until credentials are provided through approved environment configuration and the user explicitly approves the token budget.
