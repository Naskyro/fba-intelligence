# Architecture

**Last updated:** 2026-11-25

## Overview

FBA Intelligence is a **modular monolith**. One Python package, one repository, two
processes (dashboard + worker). No microservices.

```
Streamlit dashboard (127.0.0.1:8501)
        │
Application services: core/finance / core/ingestion / core/discovery
        │
Ingestion services + normalization
        │
PostgreSQL (127.0.0.1:5432, Docker or portable)
        │
Provider interface (app/providers/)
        │
Keepa API (live; blocked until credentials approved)

Manual, authorized POE CSV exports → amazon_poe/manual_import.py → PostgreSQL
```

## Processes

| Process | Entry point | Purpose |
|---------|------------|---------|
| Dashboard | `streamlit run app/dashboard/streamlit_app.py` | UI |
| Worker | `python -m app.jobs.worker` | APScheduler background jobs |

Both processes share the same codebase and database. The worker uses
`coalesce=True` and `max_instances=1` per job to prevent duplicate runs.

## Key Design Decisions

1. **Append-only observations** — no row is ever overwritten after ingestion.
   Revised values arrive as new rows. Historical decisions cannot be altered.

2. **Provider abstraction** — `app/providers/base.py` (Phase F) will allow
   Keepa to be replaced or supplemented without changing business logic.

3. **Decimal arithmetic** — all financial calculations use `decimal.Decimal`.

4. **Offline-first** — financial engine, Keepa parser, and token accounting
   all work without a live API subscription.

5. **Raw payload disabled by default** — Keepa terms require deletion on
   termination; conservative policy until confirmed.

6. **Marketplace/currency in every table** — `marketplace` and `currency`
   columns on all data tables enable future international expansion.
