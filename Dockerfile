# ── FBA Intelligence – Dockerfile ─────────────────────────────────────────────
FROM python:3.12-slim AS base

WORKDIR /workspace

# System dependencies (for psycopg2-binary, curl for healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (layer-caching)
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

# ── Application image ─────────────────────────────────────────────────────────
FROM base AS app
COPY . .
# Non-root user for safety
RUN useradd -m -u 1000 fba && chown -R fba:fba /workspace
USER fba
