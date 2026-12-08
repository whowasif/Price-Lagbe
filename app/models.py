"""Price Lagbe v2 data: settings, runs (jobs) and the changes each run proposes."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db import Base

KIND_PRICES = "prices"
KIND_NEW = "new"
KIND_FIX = "fix"

# Job status
SEARCHING = "searching"  # reading shop pages, building the list
READY = "ready"  # list ready for the user to approve
WRITING = "writing"  # writing approved items to the website
PAUSED = "paused"  # paused by you, by a lost connection or by closing the app; can be resumed
STOPPED = "stopped"  # search stopped by you; can't be resumed
FAILED = "failed"

# Item groups
G_CHANGE = "change"  # prices: price or stock differs
G_SAME = "same"  # prices: nothing to change
G_CHECK = "check"  # not sure it is the same product
G_NOTFOUND = "notfound"  # website product not found on the shop
G_NEW = "new"  # new products: not on the website
G_MAYBE = "maybe"  # new products: a similar product exists
G_EXISTS = "exists"  # new products: already on the website
G_UPDATE = "update"  # fix: details found to update

# Item result
R_NONE = ""
R_DONE = "done"
R_FAILED = "failed"


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=SEARCHING)
    shops: Mapped[list] = mapped_column(JSON, default=list)
    category_ids: Mapped[list] = mapped_column(JSON, default=list)
    category_names: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    # Where a running/paused run is, so it can continue: {"phase": "search"|"write", ...}
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    searched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    written_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list[JobItem]] = relationship(back_populates="job", cascade="all, delete-orphan")


class JobItem(Base):
    __tablename__ = "job_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    group: Mapped[str] = mapped_column(String(20), index=True)
    category_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Website product (None for new products)
    mis_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mis_name: Mapped[str] = mapped_column(String(500), default="")
    mis_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mis_in_stock: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    mis_image: Mapped[str] = mapped_column(Text, default="")

    # Shop product
    shop: Mapped[str] = mapped_column(String(40), default="")
    shop_code: Mapped[str] = mapped_column(String(80), default="")
    shop_url: Mapped[str] = mapped_column(Text, default="")
    shop_name: Mapped[str] = mapped_column(String(500), default="")
    shop_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    shop_regular_price: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    shop_in_stock: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    shop_image: Mapped[str] = mapped_column(Text, default="")

    need_link: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # candidates, highlights, proposed details

    result: Mapped[str] = mapped_column(String(20), default=R_NONE)
    result_message: Mapped[str] = mapped_column(Text, default="")

    job: Mapped[Job] = relationship(back_populates="items")
