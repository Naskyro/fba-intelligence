"""Amazon Product Opportunity Explorer manual CSV importer.

The POE tool is accessed through Seller Central (requires a Professional account).
Exports are authorized manual downloads only.  No browser automation or scraping.

Usage
-----
    from app.providers.amazon_poe.manual_import import import_poe_csv
    import_poe_csv(Path("my_poe_export.csv"), view_type="niche_summary")

The importer:
1. Hashes the file to prevent duplicate imports.
2. Does NOT assume a stable CSV schema — it inspects actual columns.
3. Stores all metrics in long format (poe_metric table) to handle schema changes.
4. Never fabricates missing values.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def hash_file(path: Path) -> str:
    """SHA-256 hash of a file's contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_poe_csv(path: Path) -> dict:
    """Inspect a POE CSV export and return schema metadata without importing.

    Returns a dict with columns, row_count, and detected niche identifier column.
    Does not require a database connection.
    """
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames or []
        rows = list(reader)
    return {
        "file": str(path),
        "file_hash": hash_file(path),
        "columns": list(columns),
        "row_count": len(rows),
        "sample_row": dict(rows[0]) if rows else {},
    }


def import_poe_csv(
    path: Path,
    view_type: Optional[str] = None,
    marketplace: str = "amazon.com",
    export_date: Optional[datetime] = None,
    notes: Optional[str] = None,
    session=None,  # SQLAlchemy Session
) -> dict:
    """Import a POE CSV export into the database.

    Returns a summary dict with import_uuid and row_count.
    Raises ValueError if the file has already been imported (duplicate hash).

    Parameters
    ----------
    path : Path
        Absolute path to the authorized POE CSV export.
    view_type : str, optional
        e.g. 'niche_summary', 'search_terms', 'top_clicked_products'.
        If not supplied, it is left as None.
    marketplace : str
        Amazon marketplace identifier (default: amazon.com).
    export_date : datetime, optional
        Date displayed in the POE tool for this export.
    notes : str, optional
        Free-form notes about this import.
    session : sqlalchemy.orm.Session, optional
        If supplied, uses this session. Otherwise opens a new one.
    """
    import csv
    import uuid as _uuid
    from app.database.models import PoeImport, PoeMetric

    file_hash = hash_file(path)

    def _do_import(sess):
        # Check for duplicate
        import sqlalchemy as sa
        existing = sess.execute(
            sa.select(PoeImport).where(PoeImport.file_hash == file_hash)
        ).scalar_one_or_none()
        if existing is not None:
            raise ValueError(
                f"This POE file has already been imported (import_uuid={existing.import_uuid})."
            )

        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            columns = reader.fieldnames or []
            rows = list(reader)

        import_obj = PoeImport(
            import_uuid=str(_uuid.uuid4()),
            marketplace=marketplace,
            export_date=export_date or datetime.now(timezone.utc),
            view_type=view_type,
            file_hash=file_hash,
            row_count=len(rows),
            imported_at=datetime.now(timezone.utc),
            notes=notes,
        )
        sess.add(import_obj)
        sess.flush()  # get import_obj.id

        # Try to identify a niche identifier column
        niche_id_col = _detect_niche_id_column(columns)
        niche_label_col = _detect_niche_label_column(columns)

        metrics = []
        for row in rows:
            niche_id = row.get(niche_id_col, "") if niche_id_col else None
            niche_label = row.get(niche_label_col, "") if niche_label_col else None
            for col, val in row.items():
                if col in (niche_id_col, niche_label_col):
                    continue
                metrics.append(PoeMetric(
                    poe_import_id=import_obj.id,
                    niche_id=niche_id,
                    niche_label=niche_label,
                    metric_name=col,
                    metric_value=val if val != "" else None,
                    marketplace=marketplace,
                ))
        sess.bulk_save_objects(metrics)
        return {"import_uuid": import_obj.import_uuid, "row_count": len(rows)}

    if session is not None:
        return _do_import(session)
    else:
        from app.database.session import get_session
        with get_session() as sess:
            result = _do_import(sess)
        return result


def _detect_niche_id_column(columns: list[str]) -> Optional[str]:
    """Heuristic: identify the niche/opportunity identifier column."""
    for candidate in ("Niche ID", "niche_id", "Opportunity ID", "opportunity_id", "ID"):
        if candidate in columns:
            return candidate
    return None


def _detect_niche_label_column(columns: list[str]) -> Optional[str]:
    """Heuristic: identify the niche/opportunity label column."""
    for candidate in ("Niche", "niche_name", "Opportunity", "opportunity_name", "Name"):
        if candidate in columns:
            return candidate
    return None
