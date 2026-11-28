#!/bin/sh
# Startup script for Railway web service.

echo "=== FBA Intelligence startup ==="

# Fix postgres:// -> postgresql:// for SQLAlchemy compatibility
if [ -n "$DATABASE_URL" ]; then
    export DATABASE_URL=$(echo "$DATABASE_URL" | sed 's|^postgres://|postgresql://|')
    echo "Running alembic migrations..."
    alembic upgrade head || echo "Migration failed — continuing anyway (DB may not be ready yet)"
else
    echo "No DATABASE_URL — skipping migrations"
fi

mkdir -p /workspace/digests

echo "Starting Streamlit on port 8501..."
exec streamlit run app/dashboard/streamlit_app.py \
    --server.port 8501 \
    --server.address "0.0.0.0" \
    --server.headless true \
    --browser.gatherUsageStats false
