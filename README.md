# FBA Intelligence

Private single-user Amazon FBA market-research and financial-analysis tool.

**This is not a SaaS product.** It is a private internal tool for one operator's
own Amazon FBA business. There is no public registration, subscription, billing,
or multi-tenant infrastructure.

---

## Status

| Phase | Status |
|-------|--------|
| A — Environment & skeleton | ✅ Complete |
| B — Financial engine | ✅ Complete (102 tests passing) |
| C — Database schema & migrations | ✅ Complete |
| D — Keepa offline tooling | ✅ Complete |
| E — Live feasibility (Milestone 0) | ⏳ Blocked — awaiting credentials & budget approval |
| F — Production ingestion (Milestone 1) | ⏳ Deferred until feasibility passes |
| G — Financial dashboard completion | 🔄 Dashboard stubs in place |
| H — Hardening & 14-day soak | ⏳ Deferred |

---

## Quick Start (local, no Docker)

```bash
# 1. Copy and configure environment
cp .env.example .env
# Edit .env — set POSTGRES_PASSWORD and DATABASE_URL at minimum

# 2. Install dependencies
pip install -e ".[dev]"

# 3. Apply database migrations (requires a running PostgreSQL)
alembic upgrade head

# 4. Start the dashboard
streamlit run app/dashboard/streamlit_app.py

# 5. Run tests (all offline, no credentials needed)
pytest tests/unit/
```

## Quick Start (Docker Compose)

```bash
cp .env.example .env
# Edit .env — set POSTGRES_PASSWORD

docker compose up db          # start database only
docker compose up             # start all services
```

Streamlit binds to `127.0.0.1:8501`. It is never publicly exposed.

---

## Repository Structure

```
app/
  config/         Settings, logging
  core/
    finance/      Unit economics, fees, scenarios, gates, cash-flow simulation
    ingestion/    (Phase F)
    discovery/    (Phase F)
    normalization/ Keepa product normalizer (Phase F)
  providers/
    keepa/        Client, parser, rate limiter, token accounting
    amazon_poe/   Manual POE CSV importer
  database/       SQLAlchemy models, session factory
  dashboard/      Streamlit pages
  jobs/           APScheduler worker
migrations/       Alembic versions
scripts/
  feasibility/    Offline and live Keepa probes
tests/
  unit/           Offline tests (102 passing)
  integration/    Requires running PostgreSQL
  fixtures/       Synthetic Keepa and finance fixtures
docs/             Architecture, methodology, known limitations
```

---

## Security

- `.env` and all backups are Git-ignored.
- Keepa API key is never logged, stored in URLs, or committed.
- Raw Keepa payload storage is **disabled by default** (`STORE_RAW_PAYLOADS=false`).
- Streamlit binds to `127.0.0.1` only.
- Live API requests require three explicit conditions: `KEEPA_LIVE_MODE=true`,
  `KEEPA_TOKEN_BUDGET > 0`, and a valid `KEEPA_API_KEY`.

---

## Important Limitations

- **This software does not predict or guarantee product success or profitability.**
- Financial calculations are estimates based on configurable assumptions.
  Validate all fee inputs against Amazon Revenue Calculator.
- Part 2 (niche scoring, demand estimation, ranking) is deferred until
  real data has been collected and evaluated.
- The 14-day unattended operation acceptance criterion (Milestone 1) has
  not yet occurred.

See `docs/known_limitations.md` for the full list.

---

## Credentials Required for Live Operation

| Credential | Purpose | Status |
|-----------|---------|--------|
| `KEEPA_API_KEY` | Keepa API requests | ⏳ Not yet configured |
| `DATABASE_URL` | PostgreSQL | Required locally |
| Amazon Professional Seller Central | POE manual exports | ⏳ Not yet confirmed |

Do not paste credentials into chat, issues, or test fixtures.
