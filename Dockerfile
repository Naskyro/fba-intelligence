# ── FBA Intelligence – Dockerfile ─────────────────────────────────────────────
FROM python:3.12-slim AS base

WORKDIR /workspace

# System deps (psycopg2-binary, curl for healthcheck)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (layer-caching)
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

# ── Application image ──────────────────────────────────────────────────────────
FROM base AS app
# Cache-bust: increment to force fresh copy of all source files
ARG CACHEBUST=2
COPY . .

# Ensure digests dir exists (Railway volume mounts here for persistence)
RUN mkdir -p /workspace/digests

# Non-root user for safety
RUN useradd -m -u 1000 fba && chown -R fba:fba /workspace
USER fba

# Default: web dashboard. Override with CMD in railway.toml for cron service.
CMD ["sh", "scripts/start.sh"]
