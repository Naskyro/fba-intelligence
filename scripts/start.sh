#!/bin/sh
# Startup script for Railway web service.
# 1. Run database migrations (safe to re-run, idempotent)
# 2. Start Streamlit dashboard on Railway's $PORT

set -e

echo "=== FBA Intelligence startup ==="

# Apply DB migrations if DATABASE_URL is set
if [ -n "$DATABASE_URL" ]; then
    echo "Running alembic migrations..."
    alembic upgrade head
    echo "Migrations done."
else
    echo "No DATABASE_URL — skipping migrations (dashboard still works without DB)"
fi

# Create digests dir in case volume isn't mounted yet
mkdir -p /workspace/digests

echo "Starting Streamlit dashboard on port ${PORT:-8501}..."
exec streamlit run app/dashboard/streamlit_app.py \
    --server.port "${PORT:-8501}" \
    --server.address "0.0.0.0" \
    --server.headless true \
    --browser.gatherUsageStats false
