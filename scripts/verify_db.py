"""Quick database connectivity verification."""
import os
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://fba_app:fbalocal2026@localhost:5432/fba_intelligence")

import sqlalchemy as sa
from app.database.session import get_session

with get_session() as session:
    tables = session.execute(
        sa.text("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
    ).fetchall()
    print(f"Connected to PostgreSQL. Tables: {len(tables)}")
    for t in tables:
        count = session.execute(sa.text(f"SELECT COUNT(*) FROM {t[0]}")).scalar()
        print(f"  {t[0]}: {count} rows")
print("\nDatabase OK.")
