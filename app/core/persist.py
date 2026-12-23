"""Small JSON key-value store that survives Railway redeploys.

Uses Postgres (table kv_store) when DATABASE_URL works; always mirrors to a local file
so local runs and DB outages still work.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
_DDL = ("CREATE TABLE IF NOT EXISTS kv_store (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
        "updated_at TIMESTAMPTZ NOT NULL DEFAULT now())")


def _db():
    try:
        import sqlalchemy as sa
        from app.database.session import get_session
        return sa, get_session
    except Exception:
        return None, None


def load_json(path: Path, default: Any) -> Any:
    sa, get_session = _db()
    if sa:
        try:
            with get_session() as s:
                s.execute(sa.text(_DDL))
                row = s.execute(sa.text("SELECT value FROM kv_store WHERE key = :k"), {"k": path.name}).first()
                if row:
                    return json.loads(row[0])
        except Exception as exc:
            log.debug("kv_store load failed (%s), using file", exc)
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def save_json(path: Path, obj: Any) -> None:
    text = json.dumps(obj, default=str)
    try:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    except OSError as exc:   # e.g. file created by root in the Railway console, dashboard runs as another user
        log.debug("file mirror write failed (%s), DB only", exc)
    sa, get_session = _db()
    if sa:
        try:
            with get_session() as s:
                s.execute(sa.text(_DDL))
                s.execute(sa.text("INSERT INTO kv_store (key, value, updated_at) VALUES (:k, :v, now()) "
                                  "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                          {"k": path.name, "v": text})
        except Exception as exc:
            log.debug("kv_store save failed (%s), file only", exc)
