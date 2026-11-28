"""add_paper_trading_tables

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-28

Adds the paper-trading schema from the spec:
  asins, snapshots, predictions, outcomes,
  config_versions, fee_cards, supplier_items, runs
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pt_config_versions",
        sa.Column("version", sa.String(64), primary_key=True),
        sa.Column("json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("notes", sa.Text(), nullable=True),
    )

    op.create_table(
        "pt_fee_cards",
        sa.Column("version", sa.String(16), primary_key=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "pt_asins",
        sa.Column("asin", sa.String(10), primary_key=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("brand", sa.String(256), nullable=True),
        sa.Column("category", sa.String(128), nullable=True),
        sa.Column("size_tier", sa.String(32), nullable=True),
        sa.Column("ship_weight_oz", sa.Numeric(8, 2), nullable=True),
        sa.Column("cubic_feet", sa.Numeric(8, 4), nullable=True),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=True),
        sa.Column("excluded_reason", sa.String(256), nullable=True),
        sa.Column("is_excluded", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_pt_asins_brand", "pt_asins", ["brand"])
    op.create_index("ix_pt_asins_category", "pt_asins", ["category"])

    op.create_table(
        "pt_snapshots",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("asin", sa.String(10), sa.ForeignKey("pt_asins.asin"), nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bb_price", sa.Numeric(12, 4), nullable=True),
        sa.Column("bb_avg_90", sa.Numeric(12, 4), nullable=True),
        sa.Column("bb_low_90", sa.Numeric(12, 4), nullable=True),
        sa.Column("monthly_sold", sa.Integer(), nullable=True),
        sa.Column("monthly_sold_missing", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("sales_rank", sa.Integer(), nullable=True),
        sa.Column("fba_offers", sa.SmallInteger(), nullable=True),
        sa.Column("competitive_fba", sa.SmallInteger(), nullable=True),
        sa.Column("fba_offers_30d_ago", sa.SmallInteger(), nullable=True),
        sa.Column("amazon_bb_share_90", sa.Numeric(5, 4), nullable=True),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("raw_ref", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_pt_snapshots_asin_taken", "pt_snapshots", ["asin", "taken_at"])
    op.create_index("ix_pt_snapshots_taken_at", "pt_snapshots", ["taken_at"])

    op.create_table(
        "pt_predictions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("asin", sa.String(10), sa.ForeignKey("pt_asins.asin"), nullable=False),
        sa.Column("snapshot_id", sa.BigInteger(), sa.ForeignKey("pt_snapshots.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_backtest", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("model_version", sa.String(32), nullable=False, server_default="v1"),
        sa.Column("config_version", sa.String(64), nullable=False),
        sa.Column("fee_card_version", sa.String(16), nullable=False, server_default="2026"),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("P", sa.Numeric(12, 4), nullable=True),
        sa.Column("P_stress", sa.Numeric(12, 4), nullable=True),
        sa.Column("fees_P", sa.Numeric(12, 4), nullable=True),
        sa.Column("fees_stress", sa.Numeric(12, 4), nullable=True),
        sa.Column("payout_P", sa.Numeric(12, 4), nullable=True),
        sa.Column("payout_stress", sa.Numeric(12, 4), nullable=True),
        sa.Column("max_cogs", sa.Numeric(12, 4), nullable=True),
        sa.Column("my_30d", sa.Numeric(12, 4), nullable=True),
        sa.Column("suggested_qty", sa.SmallInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("asin", "as_of", "config_version", name="uq_prediction_per_day"),
    )
    op.create_index("ix_pt_pred_asin", "pt_predictions", ["asin"])
    op.create_index("ix_pt_pred_decision", "pt_predictions", ["decision"])
    op.create_index("ix_pt_pred_created", "pt_predictions", ["created_at"])
    op.create_index("ix_pt_pred_as_of", "pt_predictions", ["as_of"])

    op.create_table(
        "pt_outcomes",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("prediction_id", sa.BigInteger(), sa.ForeignKey("pt_predictions.id"), nullable=False),
        sa.Column("horizon_days", sa.SmallInteger(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("actual_bb_avg", sa.Numeric(12, 4), nullable=True),
        sa.Column("actual_bb_low", sa.Numeric(12, 4), nullable=True),
        sa.Column("actual_monthly_sold", sa.Integer(), nullable=True),
        sa.Column("actual_competitive_fba", sa.SmallInteger(), nullable=True),
        sa.Column("actual_amazon_share", sa.Numeric(5, 4), nullable=True),
        sa.Column("implied_my_units", sa.Numeric(12, 4), nullable=True),
        sa.Column("profit_at_max_cogs_actual_avg", sa.Numeric(12, 4), nullable=True),
        sa.Column("price_hold", sa.Boolean(), nullable=True),
        sa.Column("sell_through_hold", sa.Boolean(), nullable=True),
        sa.Column("profit_hold", sa.Boolean(), nullable=True),
        sa.Column("competition_creep", sa.Boolean(), nullable=True),
        sa.UniqueConstraint("prediction_id", "horizon_days", name="uq_outcome_per_horizon"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pt_outcomes_pred_id", "pt_outcomes", ["prediction_id"])
    op.create_index("ix_pt_outcomes_checked", "pt_outcomes", ["checked_at"])

    op.create_table(
        "pt_runs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("job", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="running"),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("asins_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pt_runs_job_started", "pt_runs", ["job", "started_at"])

    op.create_table(
        "pt_supplier_items",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column("supplier", sa.String(128), nullable=False),
        sa.Column("upc", sa.String(32), nullable=True),
        sa.Column("asin", sa.String(10), nullable=True),
        sa.Column("unit_cost", sa.Numeric(12, 4), nullable=False),
        sa.Column("case_pack", sa.SmallInteger(), nullable=True),
        sa.Column("moq", sa.SmallInteger(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("pt_supplier_items")
    op.drop_index("ix_pt_runs_job_started", "pt_runs")
    op.drop_table("pt_runs")
    op.drop_index("ix_pt_outcomes_checked", "pt_outcomes")
    op.drop_index("ix_pt_outcomes_pred_id", "pt_outcomes")
    op.drop_table("pt_outcomes")
    op.drop_index("ix_pt_pred_as_of", "pt_predictions")
    op.drop_index("ix_pt_pred_created", "pt_predictions")
    op.drop_index("ix_pt_pred_decision", "pt_predictions")
    op.drop_index("ix_pt_pred_asin", "pt_predictions")
    op.drop_table("pt_predictions")
    op.drop_index("ix_pt_snapshots_taken_at", "pt_snapshots")
    op.drop_index("ix_pt_snapshots_asin_taken", "pt_snapshots")
    op.drop_table("pt_snapshots")
    op.drop_index("ix_pt_asins_category", "pt_asins")
    op.drop_index("ix_pt_asins_brand", "pt_asins")
    op.drop_table("pt_asins")
    op.drop_table("pt_fee_cards")
    op.drop_table("pt_config_versions")
