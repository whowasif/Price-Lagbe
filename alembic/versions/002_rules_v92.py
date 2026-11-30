"""RULES v9.2 schema: roles, MPN, stock, specs, identity_reviews

Revision ID: 002
Revises: 001
Create Date: 2026-03-30
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("sources") as batch:
        batch.add_column(sa.Column("role", sa.String(32), server_default="price_peer"))
        batch.add_column(sa.Column("sel_mpn", sa.String(300), server_default=""))
        batch.add_column(sa.Column("sel_stock", sa.String(300), server_default=""))
        batch.add_column(sa.Column("sel_cpu", sa.String(300), server_default=""))
        batch.add_column(sa.Column("sel_ram", sa.String(300), server_default=""))
        batch.add_column(sa.Column("sel_storage", sa.String(300), server_default=""))
        batch.add_column(sa.Column("sel_specs", sa.String(300), server_default=""))

    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("mpn", sa.String(120), server_default=""))
        batch.add_column(sa.Column("config_key", sa.String(200), server_default=""))
        batch.add_column(sa.Column("in_stock", sa.Boolean(), server_default=sa.true()))
        batch.add_column(sa.Column("specs", sa.Text(), server_default=""))
    op.create_index("ix_products_mpn", "products", ["mpn"])
    op.create_index("ix_products_config_key", "products", ["config_key"])

    with op.batch_alter_table("listings") as batch:
        batch.add_column(sa.Column("mpn", sa.String(120), server_default=""))
        batch.add_column(sa.Column("config_key", sa.String(200), server_default=""))
        batch.add_column(sa.Column("specs", sa.Text(), server_default=""))
        batch.add_column(sa.Column("in_stock", sa.Boolean(), nullable=True))

    with op.batch_alter_table("new_product_results") as batch:
        batch.add_column(sa.Column("mpn", sa.String(120), server_default=""))
        batch.add_column(sa.Column("config_key", sa.String(200), server_default=""))
        batch.add_column(sa.Column("specs", sa.Text(), server_default=""))

    op.create_table(
        "identity_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("runs.id", ondelete="CASCADE")),
        sa.Column("status", sa.String(40), server_default="open"),
        sa.Column("reason", sa.Text(), server_default=""),
        sa.Column("listing_name", sa.String(500), server_default=""),
        sa.Column("listing_mpn", sa.String(120), server_default=""),
        sa.Column("listing_config_key", sa.String(200), server_default=""),
        sa.Column("listing_url", sa.Text(), server_default=""),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("candidate_product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("candidate_name", sa.String(500), server_default=""),
        sa.Column("candidate_mpn", sa.String(120), server_default=""),
        sa.Column("price_minor", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_identity_reviews_status", "identity_reviews", ["status"])


def downgrade() -> None:
    op.drop_index("ix_identity_reviews_status", table_name="identity_reviews")
    op.drop_table("identity_reviews")
    with op.batch_alter_table("new_product_results") as batch:
        batch.drop_column("specs")
        batch.drop_column("config_key")
        batch.drop_column("mpn")
    with op.batch_alter_table("listings") as batch:
        batch.drop_column("in_stock")
        batch.drop_column("specs")
        batch.drop_column("config_key")
        batch.drop_column("mpn")
    op.drop_index("ix_products_config_key", table_name="products")
    op.drop_index("ix_products_mpn", table_name="products")
    with op.batch_alter_table("products") as batch:
        batch.drop_column("specs")
        batch.drop_column("in_stock")
        batch.drop_column("config_key")
        batch.drop_column("mpn")
    with op.batch_alter_table("sources") as batch:
        batch.drop_column("sel_specs")
        batch.drop_column("sel_storage")
        batch.drop_column("sel_ram")
        batch.drop_column("sel_cpu")
        batch.drop_column("sel_stock")
        batch.drop_column("sel_mpn")
        batch.drop_column("role")
