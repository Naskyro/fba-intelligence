#!/bin/sh
# Startup script for Railway web service.

echo "=== FBA Intelligence startup ==="

# Fix URL scheme for SQLAlchemy/psycopg2 compatibility
if [ -n "$DATABASE_URL" ]; then
    DATABASE_URL=$(echo "$DATABASE_URL" | sed 's|^postgres://|postgresql://|')
    DATABASE_URL=$(echo "$DATABASE_URL" | sed 's|^postgresql://|postgresql+psycopg2://|')
    export DATABASE_URL
    echo "Running alembic migrations..."
    alembic upgrade head || echo "Migration failed — continuing anyway"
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
