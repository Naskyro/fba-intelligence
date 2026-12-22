import pytest

from app.core import persist


@pytest.fixture(autouse=True)
def _no_db_persist(monkeypatch):
    """Unit tests use files only — never the shared kv_store table."""
    monkeypatch.setattr(persist, "_db", lambda: (None, None))
