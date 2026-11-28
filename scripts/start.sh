#!/bin/sh
# Startup script for Railway web service.

echo "=== FBA Intelligence startup ==="

if [ -n "$DATABASE_URL" ]; then
    # Fix URL scheme: postgres:// or postgresql:// -> postgresql+psycopg2://
    DB_URL=$(echo "$DATABASE_URL" | sed 's|^postgres://|postgresql://|')
    DB_URL=$(echo "$DB_URL" | sed 's|^postgresql://|postgresql+psycopg2://|')
    export DATABASE_URL="$DB_URL"
    echo "DATABASE_URL scheme: $(echo $DATABASE_URL | cut -d: -f1)"

    echo "Running alembic migrations..."
    alembic upgrade head && echo "Migrations OK" || {
        echo "Alembic failed — trying create_all fallback..."
        python -c "
from app.database.models import Base
from sqlalchemy import create_engine
import os
engine = create_engine(os.environ['DATABASE_URL'])
Base.metadata.create_all(engine)
print('Tables created via create_all')
" || echo "create_all also failed — continuing anyway"
    }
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
