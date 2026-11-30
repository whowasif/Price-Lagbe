"""SQLAlchemy models for Price Lagbe (RULES v9.2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")

# Slots: a=StarTech, b=Ryans (price_peer); c=Global, d=Smart (discovery)
SOURCE_SLOTS = ("a", "b", "c", "d")
ROLE_PRICE_PEER = "price_peer"
ROLE_DISCOVERY = "discovery"


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot: Mapped[str] = mapped_column(String(8), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(32), default=ROLE_PRICE_PEER)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    number_format: Mapped[str] = mapped_column(String(8), default="en")
    delay_ms: Mapped[int] = mapped_column(Integer, default=1000)
    page_limit: Mapped[int] = mapped_column(Integer, default=5)
    sel_card: Mapped[str] = mapped_column(String(300), default="")
    sel_title: Mapped[str] = mapped_column(String(300), default="")
    sel_price: Mapped[str] = mapped_column(String(300), default="")
    sel_link: Mapped[str] = mapped_column(String(300), default="")
    sel_image: Mapped[str] = mapped_column(String(300), default="")
    sel_code: Mapped[str] = mapped_column(String(300), default="")  # shop-local code
    sel_mpn: Mapped[str] = mapped_column(String(300), default="")
    sel_stock: Mapped[str] = mapped_column(String(300), default="")
    sel_cpu: Mapped[str] = mapped_column(String(300), default="")
    sel_ram: Mapped[str] = mapped_column(String(300), default="")
    sel_storage: Mapped[str] = mapped_column(String(300), default="")
    sel_specs: Mapped[str] = mapped_column(String(300), default="")
    sel_next_page: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    categories: Mapped[list[SourceCategory]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
    listings: Mapped[list[Listing]] = relationship(back_populates="source")


class SourceCategory(Base):
    __tablename__ = "source_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200), default="")
    category_url: Mapped[str] = mapped_column(Text, default="")
    search_url: Mapped[str] = mapped_column(Text, default="")

    source: Mapped[Source] = relationship(back_populates="categories")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_code: Mapped[str] = mapped_column(String(120), default="", index=True)
    mpn: Mapped[str] = mapped_column(String(120), default="", index=True)
    config_key: Mapped[str] = mapped_column(String(200), default="", index=True)
    name: Mapped[str] = mapped_column(String(500), default="")
    price_minor: Mapped[int] = mapped_column(Integer, default=0)
    cost_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    category: Mapped[str] = mapped_column(String(200), default="")
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    image_url: Mapped[str] = mapped_column(Text, default="")
    specs: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source_links: Mapped[list[ProductSourceLink]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    price_changes: Mapped[list[PriceChange]] = relationship(back_populates="product")


class ProductSourceLink(Base):
    __tablename__ = "product_source_links"
    __table_args__ = (UniqueConstraint("product_id", "source_id", name="uq_product_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text, default="")

    product: Mapped[Product] = relationship(back_populates="source_links")
    source: Mapped[Source] = relationship()


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("source_id", "canonical_url", name="uq_listing_source_url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    canonical_url: Mapped[str] = mapped_column(Text, default="")
    name: Mapped[str] = mapped_column(String(500), default="")
    price_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    product_code: Mapped[str] = mapped_column(String(120), default="")  # shop-local
    mpn: Mapped[str] = mapped_column(String(120), default="")
    config_key: Mapped[str] = mapped_column(String(200), default="")
    image_url: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(200), default="")
    specs: Mapped[str] = mapped_column(Text, default="")
    in_stock: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    last_seen_run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    source: Mapped[Source] = relationship(back_populates="listings")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="running")
    counts: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    error_summary: Mapped[str] = mapped_column(Text, default="")
    report_html: Mapped[str] = mapped_column(Text, default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)

    price_changes: Mapped[list[PriceChange]] = relationship(back_populates="run")
    new_products: Mapped[list[NewProductResult]] = relationship(back_populates="run")
    page_errors: Mapped[list[PageError]] = relationship(back_populates="run")
    identity_reviews: Mapped[list[IdentityReview]] = relationship(back_populates="run")


class PriceChange(Base):
    __tablename__ = "price_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    product_code: Mapped[str] = mapped_column(String(120), default="")
    product_name: Mapped[str] = mapped_column(String(500), default="")
    old_price_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    new_price_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    source_url: Mapped[str] = mapped_column(Text, default="")
    # written | pending_store | failed | not_updated | skipped | out_of_stock
    status: Mapped[str] = mapped_column(String(40), default="pending_store")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[Run] = relationship(back_populates="price_changes")
    product: Mapped[Optional[Product]] = relationship(back_populates="price_changes")


class NewProductResult(Base):
    __tablename__ = "new_product_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    dedupe_key: Mapped[str] = mapped_column(String(600), index=True)
    name: Mapped[str] = mapped_column(String(500), default="")
    product_code: Mapped[str] = mapped_column(String(120), default="")
    mpn: Mapped[str] = mapped_column(String(120), default="")
    config_key: Mapped[str] = mapped_column(String(200), default="")
    price_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="BDT")
    image_url: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(200), default="")
    specs: Mapped[str] = mapped_column(Text, default="")
    source_url: Mapped[str] = mapped_column(Text, default="")
    source_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    # written | pending_store | failed | skipped_duplicate | held_pending_peer_price
    status: Mapped[str] = mapped_column(String(40), default="pending_store")
    reason: Mapped[str] = mapped_column(Text, default="")
    catalog_product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[Run] = relationship(back_populates="new_products")


class IdentityReview(Base):
    """Uncertain identity only — not a full approval queue."""

    __tablename__ = "identity_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    # open | resolved_same | resolved_new | dismissed
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    listing_name: Mapped[str] = mapped_column(String(500), default="")
    listing_mpn: Mapped[str] = mapped_column(String(120), default="")
    listing_config_key: Mapped[str] = mapped_column(String(200), default="")
    listing_url: Mapped[str] = mapped_column(Text, default="")
    source_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    candidate_product_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    candidate_name: Mapped[str] = mapped_column(String(500), default="")
    candidate_mpn: Mapped[str] = mapped_column(String(120), default="")
    price_minor: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped[Run] = relationship(back_populates="identity_reviews")


class PageError(Base):
    __tablename__ = "page_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    source_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    url: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[Run] = relationship(back_populates="page_errors")


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
