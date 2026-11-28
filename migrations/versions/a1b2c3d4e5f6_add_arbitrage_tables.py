"""add_arbitrage_tables

Revision ID: a1b2c3d4e5f6
Revises: 70108e44951f
Create Date: 2026-11-25

Adds:
  - eligibility_check: SP-API gating results per ASIN
  - sourcing_opportunity: a deal found at a retailer for a given ASIN
"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "70108e44951f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "eligibility_check",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("asin", sa.String(10), nullable=False),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("marketplace_id", sa.String(32), nullable=True),
        sa.Column("status", sa.String(32), nullable=False),   # ELIGIBLE / NOT_ELIGIBLE / UNKNOWN / ERROR
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("condition_types", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("checked_live", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("checked_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_eligibility_asin_marketplace", "eligibility_check", ["asin", "marketplace"])
    op.create_index("ix_eligibility_checked_at", "eligibility_check", ["checked_at"])

    op.create_table(
        "sourcing_opportunity",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("asin", sa.String(10), nullable=False),
        sa.Column("marketplace", sa.String(32), nullable=False, server_default="amazon.com"),
        sa.Column("source_retailer", sa.String(128), nullable=True),  # e.g. "walmart.com"
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_cost", sa.Numeric(12, 4), nullable=False),
        sa.Column("recommended_sell_price", sa.Numeric(12, 4), nullable=True),
        sa.Column("current_buybox_price", sa.Numeric(12, 4), nullable=True),
        sa.Column("avg_90d_buybox_price", sa.Numeric(12, 4), nullable=True),
        sa.Column("referral_fee", sa.Numeric(12, 4), nullable=True),
        sa.Column("fba_fee", sa.Numeric(12, 4), nullable=True),
        sa.Column("contribution", sa.Numeric(12, 4), nullable=True),
        sa.Column("roi_pct", sa.Numeric(8, 2), nullable=True),
        sa.Column("break_even_source_cost", sa.Numeric(12, 4), nullable=True),
        sa.Column("gate", sa.String(32), nullable=False, server_default="UNKNOWN"),
        sa.Column("gate_reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("amazon_is_seller", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("seller_count_fba", sa.SmallInteger(), nullable=True),
        sa.Column("monthly_sold_estimate", sa.Integer(), nullable=True),
        sa.Column("monthly_sold_is_missing", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("is_price_volatile", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("seller_amp_url", sa.Text(), nullable=True),
        sa.Column("eligibility_check_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["eligibility_check_id"], ["eligibility_check.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sourcing_opp_asin", "sourcing_opportunity", ["asin"])
    op.create_index("ix_sourcing_opp_gate", "sourcing_opportunity", ["gate"])
    op.create_index("ix_sourcing_opp_roi", "sourcing_opportunity", ["roi_pct"])
    op.create_index("ix_sourcing_opp_created", "sourcing_opportunity", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_sourcing_opp_created", "sourcing_opportunity")
    op.drop_index("ix_sourcing_opp_roi", "sourcing_opportunity")
    op.drop_index("ix_sourcing_opp_gate", "sourcing_opportunity")
    op.drop_index("ix_sourcing_opp_asin", "sourcing_opportunity")
    op.drop_table("sourcing_opportunity")
    op.drop_index("ix_eligibility_checked_at", "eligibility_check")
    op.drop_index("ix_eligibility_asin_marketplace", "eligibility_check")
    op.drop_table("eligibility_check")
