"""initial schema

Revision ID: 001
Revises:
Create Date: 2026-03-30
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slot", sa.String(8), unique=True, nullable=False),
        sa.Column("name", sa.String(200), server_default=""),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false()),
        sa.Column("currency", sa.String(8), server_default="BDT"),
        sa.Column("number_format", sa.String(8), server_default="en"),
        sa.Column("delay_ms", sa.Integer(), server_default="1000"),
        sa.Column("page_limit", sa.Integer(), server_default="5"),
        sa.Column("sel_card", sa.String(300), server_default=""),
        sa.Column("sel_title", sa.String(300), server_default=""),
        sa.Column("sel_price", sa.String(300), server_default=""),
        sa.Column("sel_link", sa.String(300), server_default=""),
        sa.Column("sel_image", sa.String(300), server_default=""),
        sa.Column("sel_code", sa.String(300), server_default=""),
        sa.Column("sel_next_page", sa.String(300), server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "source_categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="CASCADE")),
        sa.Column("name", sa.String(200), server_default=""),
        sa.Column("category_url", sa.Text(), server_default=""),
        sa.Column("search_url", sa.Text(), server_default=""),
    )
    op.create_table(
        "runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(40), server_default="running"),
        sa.Column("counts", sa.JSON(), server_default="{}"),
        sa.Column("error_summary", sa.Text(), server_default=""),
        sa.Column("report_html", sa.Text(), server_default=""),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false()),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_code", sa.String(120), server_default=""),
        sa.Column("name", sa.String(500), server_default=""),
        sa.Column("price_minor", sa.Integer(), server_default="0"),
        sa.Column("cost_minor", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(8), server_default="BDT"),
        sa.Column("category", sa.String(200), server_default=""),
        sa.Column("paused", sa.Boolean(), server_default=sa.false()),
        sa.Column("external_id", sa.String(200), nullable=True),
        sa.Column("image_url", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_products_product_code", "products", ["product_code"])
    op.create_table(
        "product_source_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE")),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="CASCADE")),
        sa.Column("url", sa.Text(), server_default=""),
        sa.UniqueConstraint("product_id", "source_id", name="uq_product_source"),
    )
    op.create_table(
        "listings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="CASCADE")),
        sa.Column("canonical_url", sa.Text(), server_default=""),
        sa.Column("name", sa.String(500), server_default=""),
        sa.Column("price_minor", sa.Integer(), nullable=True),
        sa.Column("product_code", sa.String(120), server_default=""),
        sa.Column("image_url", sa.Text(), server_default=""),
        sa.Column("category", sa.String(200), server_default=""),
        sa.Column("last_seen_run_id", sa.Integer(), sa.ForeignKey("runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("source_id", "canonical_url", name="uq_listing_source_url"),
    )
    op.create_table(
        "price_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("runs.id", ondelete="CASCADE")),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("product_code", sa.String(120), server_default=""),
        sa.Column("product_name", sa.String(500), server_default=""),
        sa.Column("old_price_minor", sa.Integer(), nullable=True),
        sa.Column("new_price_minor", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(8), server_default="BDT"),
        sa.Column("source_url", sa.Text(), server_default=""),
        sa.Column("status", sa.String(40), server_default="pending_store"),
        sa.Column("reason", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "new_product_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("runs.id", ondelete="CASCADE")),
        sa.Column("dedupe_key", sa.String(600)),
        sa.Column("name", sa.String(500), server_default=""),
        sa.Column("product_code", sa.String(120), server_default=""),
        sa.Column("price_minor", sa.Integer(), nullable=True),
        sa.Column("currency", sa.String(8), server_default="BDT"),
        sa.Column("image_url", sa.Text(), server_default=""),
        sa.Column("category", sa.String(200), server_default=""),
        sa.Column("source_url", sa.Text(), server_default=""),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(40), server_default="pending_store"),
        sa.Column("reason", sa.Text(), server_default=""),
        sa.Column("catalog_product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_new_product_results_dedupe_key", "new_product_results", ["dedupe_key"])
    op.create_table(
        "page_errors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("runs.id", ondelete="CASCADE")),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("url", sa.Text(), server_default=""),
        sa.Column("reason", sa.Text(), server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", sa.JSON(), server_default="{}"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("app_settings")
    op.drop_table("page_errors")
    op.drop_index("ix_new_product_results_dedupe_key", table_name="new_product_results")
    op.drop_table("new_product_results")
    op.drop_table("price_changes")
    op.drop_table("listings")
    op.drop_table("product_source_links")
    op.drop_index("ix_products_product_code", table_name="products")
    op.drop_table("products")
    op.drop_table("runs")
    op.drop_table("source_categories")
    op.drop_table("sources")
