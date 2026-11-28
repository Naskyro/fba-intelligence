"""SQLAlchemy ORM models.

Design principles
-----------------
- All timestamps stored as UTC.
- Monetary fields stored as NUMERIC(12, 4) for sub-cent precision in intermediate
  calculations; display rounding is done in the application layer.
- marketplace and currency identifiers are always stored to support
  future international expansion without schema changes.
- Append-only observation pattern: rows are never updated after ingestion.
  Revised values arrive as new rows with an updated provider_observed_at.
- JSONB is used only for genuinely variable/experimental fields.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.sql import func


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    from datetime import timezone
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


# ── Provenance and operations ─────────────────────────────────────────────────

class Source(Base):
    """Named data source / provider."""
    __tablename__ = "source"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConfigVersion(Base):
    """Versioned configuration snapshots (ingestion parameters, feature flags)."""
    __tablename__ = "config_version"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    label: Mapped[str | None] = mapped_column(String(128))
    config_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IngestRun(Base):
    """A single scheduled or manual ingestion run."""
    __tablename__ = "ingest_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_uuid: Mapped[str] = mapped_column(String(36), nullable=False, unique=True, default=_uuid)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    config_version_id: Mapped[int | None] = mapped_column(ForeignKey("config_version.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running")
    # running / completed / failed / cancelled
    error_message: Mapped[str | None] = mapped_column(Text)
    tokens_consumed: Mapped[int | None] = mapped_column(Integer)
    tokens_budget: Mapped[int | None] = mapped_column(Integer)
    items_attempted: Mapped[int] = mapped_column(Integer, default=0)
    items_succeeded: Mapped[int] = mapped_column(Integer, default=0)
    items_failed: Mapped[int] = mapped_column(Integer, default=0)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB)


class ProviderRequest(Base):
    """Individual provider API requests with cost accounting."""
    __tablename__ = "provider_request"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_run.id"))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    # URL is stored WITHOUT credentials; key is never logged
    request_url_redacted: Mapped[str | None] = mapped_column(Text)
    request_hash: Mapped[str | None] = mapped_column(String(64))
    """Deterministic hash of normalized request parameters (not URL, to avoid credential leaks)."""
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    tokens_consumed: Mapped[int | None] = mapped_column(Integer)
    tokens_left: Mapped[int | None] = mapped_column(Integer)
    refill_rate: Mapped[int | None] = mapped_column(Integer)
    response_size_bytes: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_provider_request_ingest_run", "ingest_run_id"),
        Index("ix_provider_request_requested_at", "requested_at"),
        Index("ix_provider_request_hash", "request_hash"),
    )


class RawPayload(Base):
    """Raw provider response storage (disabled by default; see STORE_RAW_PAYLOADS).

    WARNING: Keepa licensing terms restrict raw data retention.
    This table must only be populated when STORE_RAW_PAYLOADS=true and
    licensing has been confirmed.  Upon subscription termination, all rows
    must be deleted within 60 days.
    """
    __tablename__ = "raw_payload"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    provider_request_id: Mapped[int | None] = mapped_column(ForeignKey("provider_request.id"))
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Payload stored as JSONB; large responses should be stored as compressed binary externally
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    retention_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_raw_payload_hash", "payload_hash"),
        Index("ix_raw_payload_retention", "retention_expires_at"),
    )


# ── Product catalog ───────────────────────────────────────────────────────────

class Product(Base):
    """Core product record. One row per ASIN × marketplace."""
    __tablename__ = "product"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    asin: Mapped[str] = mapped_column(String(10), nullable=False)
    marketplace: Mapped[str] = mapped_column(String(32), nullable=False, default="amazon.com")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    # Convenience current-state fields (authoritative history is in product_snapshot)
    title: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(String(256))
    product_type: Mapped[int | None] = mapped_column(SmallInteger)
    """Keepa productType: 0=standard, 1=downloadable, 2=ebook, 3=inaccessible, 4=invalid, 5=variation_parent."""
    root_category_id: Mapped[int | None] = mapped_column(BigInteger)
    parent_asin: Mapped[str | None] = mapped_column(String(10))
    is_variation_parent: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Keepa 'trackingSince' converted to UTC."""
    last_ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (
        UniqueConstraint("asin", "marketplace", name="uq_product_asin_marketplace"),
        Index("ix_product_brand", "brand"),
        Index("ix_product_parent_asin", "parent_asin"),
    )


class ProductSnapshot(Base):
    """Point-in-time snapshot of product scalar fields (append-only)."""
    __tablename__ = "product_snapshot"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), nullable=False)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_run.id"))
    # Three timestamps
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When this data point was valid according to the provider."""
    provider_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """When Keepa last updated this product."""
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    """When this row was written to our database (knowledge time)."""
    # Scalar fields from Keepa product object
    title: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(String(256))
    product_type: Mapped[int | None] = mapped_column(SmallInteger)
    root_category_id: Mapped[int | None] = mapped_column(BigInteger)
    parent_asin: Mapped[str | None] = mapped_column(String(10))
    # Dimensions and weight (Keepa units: mm and grams)
    package_length_mm: Mapped[int | None] = mapped_column(Integer)
    package_width_mm: Mapped[int | None] = mapped_column(Integer)
    package_height_mm: Mapped[int | None] = mapped_column(Integer)
    package_weight_g: Mapped[int | None] = mapped_column(Integer)
    # Fees (stored in smallest currency unit, e.g. USD cents)
    fba_pick_pack_fee_cents: Mapped[int | None] = mapped_column(Integer)
    referral_fee_percent: Mapped[int | None] = mapped_column(SmallInteger)
    # Monthly sold badge (Amazon's "bought past month"; commonly missing)
    monthly_sold: Mapped[int | None] = mapped_column(Integer)
    """NULL = not available (not zero). Zero means zero badge value."""
    monthly_sold_is_missing: Mapped[bool] = mapped_column(Boolean, default=True)
    # Risk flags
    return_rate_flag: Mapped[int | None] = mapped_column(SmallInteger)
    """0=unavailable, 1=average, 2=low, 3=high (from Keepa returnRate)."""
    is_hazardous: Mapped[bool | None] = mapped_column(Boolean)
    has_battery: Mapped[bool | None] = mapped_column(Boolean)
    # Remaining variable fields
    extras: Mapped[dict | None] = mapped_column(JSONB)
    """Non-critical or experimental fields stored as JSONB."""
    snapshot_hash: Mapped[str | None] = mapped_column(String(64))
    """SHA-256 of the normalized snapshot for deduplication."""

    __table_args__ = (
        Index("ix_snapshot_product_ingested", "product_id", "ingested_at"),
        Index("ix_snapshot_hash", "snapshot_hash"),
    )


class HistoryPoint(Base):
    """Single time-series data point for a product metric (append-only).

    Covers: prices (Buy Box, Amazon, 3P FBA/FBM), sales rank, review count/rating,
    stock, monthly-sold history, and other Keepa history arrays.

    Deduplication: identical (product_id, metric, keepa_time) rows are skipped
    on ingestion, unless the value differs (which produces a new row marked as revised).
    """
    __tablename__ = "history_point"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), nullable=False)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_run.id"))
    metric: Mapped[str] = mapped_column(String(64), nullable=False)
    """Metric name, e.g. 'price_amazon', 'price_buybox', 'sales_rank', 'review_count'."""
    keepa_time: Mapped[int | None] = mapped_column(Integer)
    """Keepa-time minutes. Convert: (keepa_time + 21_564_000) * 60 = Unix seconds UTC."""
    event_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """event_utc derived from keepa_time for query convenience."""
    value_int: Mapped[int | None] = mapped_column(Integer)
    """Integer value (prices in cents, ranks as integers)."""
    is_missing: Mapped[bool] = mapped_column(Boolean, default=False)
    """True when Keepa sentinel -1 was present (no offer / out of stock)."""
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    is_revised: Mapped[bool] = mapped_column(Boolean, default=False)
    """True when a later ingestion reported a different value for the same keepa_time."""

    __table_args__ = (
        Index("ix_history_product_metric_time", "product_id", "metric", "event_utc"),
        Index("ix_history_ingested", "ingested_at"),
    )


# ── Discovery ─────────────────────────────────────────────────────────────────

class DiscoveryQuery(Base):
    """A normalized provider discovery query with deterministic hash."""
    __tablename__ = "discovery_query"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    query_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("source.id"))
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    query_params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")
    estimated_token_cost: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DiscoveryResult(Base):
    """ASINs returned by a discovery query execution."""
    __tablename__ = "discovery_result"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    discovery_query_id: Mapped[int] = mapped_column(ForeignKey("discovery_query.id"), nullable=False)
    ingest_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingest_run.id"))
    asin: Mapped[str] = mapped_column(String(10), nullable=False)
    position: Mapped[int | None] = mapped_column(Integer)
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_token_cost: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = (
        UniqueConstraint("discovery_query_id", "ingest_run_id", "asin",
                         name="uq_discovery_result_query_run_asin"),
        Index("ix_discovery_result_asin", "asin"),
    )


# ── Niche / POE ───────────────────────────────────────────────────────────────

class PoeImport(Base):
    """An authorized Amazon Product Opportunity Explorer CSV export."""
    __tablename__ = "poe_import"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    import_uuid: Mapped[str] = mapped_column(String(36), nullable=False, unique=True, default=_uuid)
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")
    export_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    view_type: Mapped[str | None] = mapped_column(String(64))
    """e.g. 'niche_summary', 'search_terms', 'top_clicked_products'"""
    file_hash: Mapped[str | None] = mapped_column(String(64))
    row_count: Mapped[int | None] = mapped_column(Integer)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notes: Mapped[str | None] = mapped_column(Text)


class PoeMetric(Base):
    """Individual metric rows from a POE export (long format)."""
    __tablename__ = "poe_metric"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    poe_import_id: Mapped[int] = mapped_column(ForeignKey("poe_import.id"), nullable=False)
    niche_id: Mapped[str | None] = mapped_column(String(256))
    niche_label: Mapped[str | None] = mapped_column(String(512))
    metric_name: Mapped[str] = mapped_column(String(128), nullable=False)
    metric_value: Mapped[str | None] = mapped_column(Text)
    """Stored as text to handle varying types; application layer parses."""
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")

    __table_args__ = (
        Index("ix_poe_metric_niche", "niche_id"),
        Index("ix_poe_metric_import", "poe_import_id"),
    )


# ── Finance ───────────────────────────────────────────────────────────────────

class FinancialAssumptionSet(Base):
    """Versioned financial assumption set stored in the database."""
    __tablename__ = "financial_assumption_set"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_uuid: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    label: Mapped[str | None] = mapped_column(String(128))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")
    assumptions_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    is_actual: Mapped[bool] = mapped_column(Boolean, default=False)
    """True if inputs are from real quotes/invoices. False = hypothetical."""


class FinancialResult(Base):
    """Unit-economics result persisted for a specific product and assumption set."""
    __tablename__ = "financial_result"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    assumption_set_id: Mapped[int] = mapped_column(ForeignKey("financial_assumption_set.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    scenario: Mapped[str] = mapped_column(String(32), nullable=False, default="A_BASE")
    selling_price: Mapped[float | None] = mapped_column(Numeric(12, 4))
    landed_cost: Mapped[float | None] = mapped_column(Numeric(12, 4))
    contribution: Mapped[float | None] = mapped_column(Numeric(12, 4))
    contribution_margin: Mapped[float | None] = mapped_column(Numeric(8, 6))
    gate_state: Mapped[str | None] = mapped_column(String(32))
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_financial_result_assumption", "assumption_set_id"),
        Index("ix_financial_result_product", "product_id"),
    )


class CashFlowSimulation(Base):
    """A versioned cash-flow simulation run."""
    __tablename__ = "cash_flow_simulation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assumption_set_id: Mapped[int] = mapped_column(ForeignKey("financial_assumption_set.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    params_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    total_units_sold: Mapped[float | None] = mapped_column(Numeric(12, 2))
    total_contribution: Mapped[float | None] = mapped_column(Numeric(12, 4))
    ending_cash: Mapped[float | None] = mapped_column(Numeric(12, 4))
    cash_shortfall_week: Mapped[int | None] = mapped_column(SmallInteger)
    warnings_json: Mapped[list | None] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Research / watchlist ──────────────────────────────────────────────────────

class Candidate(Base):
    """A product under active research consideration."""
    __tablename__ = "candidate"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    asin: Mapped[str | None] = mapped_column(String(10))
    marketplace: Mapped[str] = mapped_column(String(32), default="amazon.com")
    status: Mapped[str] = mapped_column(String(32), default="researching")
    # researching / shortlisted / rejected / archived
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_candidate_status", "status"),
    )


class ScanResult(Base):
    """Every product scored by the daily scan — the raw material for learning.

    Each row = one product scored in one scan run.
    Over time this table shows which categories consistently produce
    candidates, which products hold their price, and which thresholds
    need adjustment.
    """
    __tablename__ = "scan_result"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    scan_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    asin: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(128))
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    # CANDIDATE / BUY / REJECT
    bb_price: Mapped[float | None] = mapped_column(Numeric(10, 2))
    max_cogs: Mapped[float | None] = mapped_column(Numeric(10, 2))
    roi_pct: Mapped[float | None] = mapped_column(Numeric(6, 2))
    monthly_sold: Mapped[int | None] = mapped_column(Integer)
    fba_sellers: Mapped[int | None] = mapped_column(SmallInteger)
    amazon_on_listing: Mapped[bool] = mapped_column(Boolean, default=False)
    filter_reasons: Mapped[list | None] = mapped_column(JSONB)
    # Price tracking — updated by daily snapshots to measure price stability
    price_at_find: Mapped[float | None] = mapped_column(Numeric(10, 2))
    price_7d: Mapped[float | None] = mapped_column(Numeric(10, 2))
    price_14d: Mapped[float | None] = mapped_column(Numeric(10, 2))
    price_held: Mapped[bool | None] = mapped_column(Boolean)
    # NULL until enough data, then True/False

    __table_args__ = (
        Index("ix_scan_result_date", "scan_date"),
        Index("ix_scan_result_asin", "asin"),
        Index("ix_scan_result_category", "category"),
        Index("ix_scan_result_decision", "decision"),
    )


class ResearchNote(Base):
    """Free-form research notes attached to a product or candidate."""
    __tablename__ = "research_note"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidate.id"))
    product_id: Mapped[int | None] = mapped_column(ForeignKey("product.id"))
    note_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
