# ── FBA Intelligence – Dockerfile ─────────────────────────────────────────────
FROM python:3.12-slim AS base

WORKDIR /workspace

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Cache-bust: increment this to force full pip reinstall with updated deps
ARG CACHEBUST=4
ENV PYTHONPATH=/workspace

COPY pyproject.toml ./
RUN pip install --no-cache-dir -e ".[dev]"

# ── Application image ──────────────────────────────────────────────────────────
FROM base AS app
ENV PYTHONPATH=/workspace
COPY . .

# Ensure digests dir exists
RUN mkdir -p /workspace/digests

# Non-root user for safety
RUN useradd -m -u 1000 fba && chown -R fba:fba /workspace
USER fba

CMD ["sh", "scripts/start.sh"]
