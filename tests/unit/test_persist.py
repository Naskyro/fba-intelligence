from pathlib import Path

from app.core import persist


def test_save_json_survives_unwritable_file(monkeypatch, tmp_path):
    monkeypatch.setattr(persist, "_db", lambda: (None, None))

    def boom(self, *a, **k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(Path, "write_text", boom)
    persist.save_json(tmp_path / "x.json", {"a": 1})   # must not raise
