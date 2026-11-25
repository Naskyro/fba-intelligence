"""initial_schema

Revision ID: 70108e44951f
Revises:
Create Date: 2026-11-25

Creates all core tables for FBA Intelligence Part 1:
  - Provenance / operations: source, config_version, ingest_run, provider_request, raw_payload
  - Product catalog: product, product_snapshot, history_point
  - Discovery: discovery_query, discovery_result
  - Niche / POE: poe_import, poe_metric
  - Finance: financial_assumption_set, financial_result, cash_flow_simulation
  - Research: candidate, research_note
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers
revision: str = "70108e44951f"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── source ────────────────────────────────────────────────────────────────
    op.create_table(
        "source",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    # ── config_version ────────────────────────────────────────────────────────
    op.create_table(
        "config_version",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("version_hash", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=True),
        sa.Column("config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_hash"),
    )

    # ── ingest_run ────────────────────────────────────────────────────────────
    op.create_table(
        "ingest_run",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_uuid", sa.String(36), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("config_version_id", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="running"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("tokens_consumed", sa.Integer(), nullable=True),
        sa.Column("tokens_budget", sa.Integer(), nullable=True),
        sa.Column("items_attempted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items_succeeded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("items_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"]),
        sa.ForeignKeyConstraint(["config_version_id"], ["config_version.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_uuid"),
    )

    # ── provider_request ──────────────────────────────────────────────────────
    op.create_table(
        "provider_request",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("ingest_run_id", sa.BigInteger(), nullable=True),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("request_url_redacted", sa.Text(), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("http_status", sa.SmallInteger(), nullable=True),
        sa.Column("tokens_consumed", sa.Integer(), nullable=True),
        sa.Column("tokens_left", sa.Integer(), nullable=True),
        sa.Column("refill_rate", sa.Integer(), nullable=True),
        sa.Column("response_size_bytes", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["ingest_run_id"], ["ingest_run.id"]),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_provider_request_ingest_run", "provider_request", ["ingest_run_id"])
    op.create_index("ix_provider_request_requested_at", "provider_request", ["requested_at"])
    op.create_index("ix_provider_request_hash", "provider_request", ["request_hash"])

    # ── raw_payload ───────────────────────────────────────────────────────────
    op.create_table(
        "raw_payload",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("provider_request_id", sa.BigInteger(), nullable=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("retention_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["provider_request_id"], ["provider_request.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_raw_payload_hash", "raw_payload", ["payload_hash"])
    op.create_index("ix_raw_payload_retention", "raw_payload", ["retention_expires_at"])

    # ── product ───────────────────────────────────────────────────────────────
    op.create_table(
        "product",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("asin", sa.String(10), nullable=False),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("brand", sa.String(256), nullable=True),
        sa.Column("product_type", sa.SmallInteger(), nullable=True),
        sa.Column("root_category_id", sa.BigInteger(), nullable=True),
        sa.Column("parent_asin", sa.String(10), nullable=True),
        sa.Column("is_variation_parent", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("asin", "marketplace", name="uq_product_asin_marketplace"),
    )
    op.create_index("ix_product_brand", "product", ["brand"])
    op.create_index("ix_product_parent_asin", "product", ["parent_asin"])

    # ── product_snapshot ──────────────────────────────────────────────────────
    op.create_table(
        "product_snapshot",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("ingest_run_id", sa.BigInteger(), nullable=True),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("brand", sa.String(256), nullable=True),
        sa.Column("product_type", sa.SmallInteger(), nullable=True),
        sa.Column("root_category_id", sa.BigInteger(), nullable=True),
        sa.Column("parent_asin", sa.String(10), nullable=True),
        sa.Column("package_length_mm", sa.Integer(), nullable=True),
        sa.Column("package_width_mm", sa.Integer(), nullable=True),
        sa.Column("package_height_mm", sa.Integer(), nullable=True),
        sa.Column("package_weight_g", sa.Integer(), nullable=True),
        sa.Column("fba_pick_pack_fee_cents", sa.Integer(), nullable=True),
        sa.Column("referral_fee_percent", sa.SmallInteger(), nullable=True),
        sa.Column("monthly_sold", sa.Integer(), nullable=True),
        sa.Column("monthly_sold_is_missing", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("return_rate_flag", sa.SmallInteger(), nullable=True),
        sa.Column("is_hazardous", sa.Boolean(), nullable=True),
        sa.Column("has_battery", sa.Boolean(), nullable=True),
        sa.Column("extras", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("snapshot_hash", sa.String(64), nullable=True),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.ForeignKeyConstraint(["ingest_run_id"], ["ingest_run.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_snapshot_product_ingested", "product_snapshot", ["product_id", "ingested_at"])
    op.create_index("ix_snapshot_hash", "product_snapshot", ["snapshot_hash"])

    # ── history_point ─────────────────────────────────────────────────────────
    op.create_table(
        "history_point",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("ingest_run_id", sa.BigInteger(), nullable=True),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("keepa_time", sa.Integer(), nullable=True),
        sa.Column("event_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("value_int", sa.Integer(), nullable=True),
        sa.Column("is_missing", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("ingested_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("is_revised", sa.Boolean(), nullable=False, server_default="false"),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.ForeignKeyConstraint(["ingest_run_id"], ["ingest_run.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_history_product_metric_time", "history_point", ["product_id", "metric", "event_utc"])
    op.create_index("ix_history_ingested", "history_point", ["ingested_at"])

    # ── discovery_query ───────────────────────────────────────────────────────
    op.create_table(
        "discovery_query",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("query_hash", sa.String(64), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("endpoint", sa.String(128), nullable=False),
        sa.Column("query_params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("estimated_token_cost", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["source_id"], ["source.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("query_hash"),
    )

    # ── discovery_result ──────────────────────────────────────────────────────
    op.create_table(
        "discovery_result",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("discovery_query_id", sa.BigInteger(), nullable=False),
        sa.Column("ingest_run_id", sa.BigInteger(), nullable=True),
        sa.Column("asin", sa.String(10), nullable=False),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actual_token_cost", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["discovery_query_id"], ["discovery_query.id"]),
        sa.ForeignKeyConstraint(["ingest_run_id"], ["ingest_run.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("discovery_query_id", "ingest_run_id", "asin",
                            name="uq_discovery_result_query_run_asin"),
    )
    op.create_index("ix_discovery_result_asin", "discovery_result", ["asin"])

    # ── poe_import ────────────────────────────────────────────────────────────
    op.create_table(
        "poe_import",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("import_uuid", sa.String(36), nullable=False),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("export_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("view_type", sa.String(64), nullable=True),
        sa.Column("file_hash", sa.String(64), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("import_uuid"),
    )

    # ── poe_metric ────────────────────────────────────────────────────────────
    op.create_table(
        "poe_metric",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("poe_import_id", sa.Integer(), nullable=False),
        sa.Column("niche_id", sa.String(256), nullable=True),
        sa.Column("niche_label", sa.String(512), nullable=True),
        sa.Column("metric_name", sa.String(128), nullable=False),
        sa.Column("metric_value", sa.Text(), nullable=True),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.ForeignKeyConstraint(["poe_import_id"], ["poe_import.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_poe_metric_niche", "poe_metric", ["niche_id"])
    op.create_index("ix_poe_metric_import", "poe_metric", ["poe_import_id"])

    # ── financial_assumption_set ───────────────────────────────────────────────
    op.create_table(
        "financial_assumption_set",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("version_uuid", sa.String(36), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("label", sa.String(128), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("assumptions_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("is_actual", sa.Boolean(), nullable=False, server_default="false"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("version_uuid"),
        sa.UniqueConstraint("fingerprint"),
    )

    # ── financial_result ──────────────────────────────────────────────────────
    op.create_table(
        "financial_result",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("assumption_set_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("scenario", sa.String(32), nullable=False, server_default="A_BASE"),
        sa.Column("selling_price", sa.Numeric(12, 4), nullable=True),
        sa.Column("landed_cost", sa.Numeric(12, 4), nullable=True),
        sa.Column("contribution", sa.Numeric(12, 4), nullable=True),
        sa.Column("contribution_margin", sa.Numeric(8, 6), nullable=True),
        sa.Column("gate_state", sa.String(32), nullable=True),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["assumption_set_id"], ["financial_assumption_set.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_financial_result_assumption", "financial_result", ["assumption_set_id"])
    op.create_index("ix_financial_result_product", "financial_result", ["product_id"])

    # ── cash_flow_simulation ──────────────────────────────────────────────────
    op.create_table(
        "cash_flow_simulation",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("assumption_set_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("params_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_units_sold", sa.Numeric(12, 2), nullable=True),
        sa.Column("total_contribution", sa.Numeric(12, 4), nullable=True),
        sa.Column("ending_cash", sa.Numeric(12, 4), nullable=True),
        sa.Column("cash_shortfall_week", sa.SmallInteger(), nullable=True),
        sa.Column("warnings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["assumption_set_id"], ["financial_assumption_set.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # ── candidate ─────────────────────────────────────────────────────────────
    op.create_table(
        "candidate",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("asin", sa.String(10), nullable=True),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("status", sa.String(32), nullable=False, server_default="researching"),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_candidate_status", "candidate", ["status"])

    # ── research_note ─────────────────────────────────────────────────────────
    op.create_table(
        "research_note",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=True),
        sa.Column("product_id", sa.BigInteger(), nullable=True),
        sa.Column("note_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidate.id"]),
        sa.ForeignKeyConstraint(["product_id"], ["product.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("research_note")
    op.drop_table("candidate")
    op.drop_table("cash_flow_simulation")
    op.drop_index("ix_financial_result_product", "financial_result")
    op.drop_index("ix_financial_result_assumption", "financial_result")
    op.drop_table("financial_result")
    op.drop_table("financial_assumption_set")
    op.drop_index("ix_poe_metric_import", "poe_metric")
    op.drop_index("ix_poe_metric_niche", "poe_metric")
    op.drop_table("poe_metric")
    op.drop_table("poe_import")
    op.drop_index("ix_discovery_result_asin", "discovery_result")
    op.drop_table("discovery_result")
    op.drop_table("discovery_query")
    op.drop_index("ix_history_ingested", "history_point")
    op.drop_index("ix_history_product_metric_time", "history_point")
    op.drop_table("history_point")
    op.drop_index("ix_snapshot_hash", "product_snapshot")
    op.drop_index("ix_snapshot_product_ingested", "product_snapshot")
    op.drop_table("product_snapshot")
    op.drop_index("ix_product_parent_asin", "product")
    op.drop_index("ix_product_brand", "product")
    op.drop_table("product")
    op.drop_index("ix_raw_payload_retention", "raw_payload")
    op.drop_index("ix_raw_payload_hash", "raw_payload")
    op.drop_table("raw_payload")
    op.drop_index("ix_provider_request_hash", "provider_request")
    op.drop_index("ix_provider_request_requested_at", "provider_request")
    op.drop_index("ix_provider_request_ingest_run", "provider_request")
    op.drop_table("provider_request")
    op.drop_table("ingest_run")
    op.drop_table("config_version")
    op.drop_table("source")
