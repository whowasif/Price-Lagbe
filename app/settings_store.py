"""Read/write app_settings rows; seed defaults."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.config import (
    DEFAULT_EMAIL,
    DEFAULT_PRICE_RULE,
    DEFAULT_SCHEDULE,
    DEFAULT_SOURCES,
    DEFAULT_STORE_API,
)
from app.models import AppSetting, Source


def get_setting(db: Session, key: str, default: dict | None = None) -> dict[str, Any]:
    row = db.get(AppSetting, key)
    if not row:
        return dict(default or {})
    merged = dict(default or {})
    merged.update(dict(row.value or {}))
    return merged


def set_setting(db: Session, key: str, value: dict[str, Any]) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=value)
        db.add(row)
    else:
        row.value = value
    db.commit()


def get_store_api(db: Session) -> dict[str, Any]:
    return get_setting(db, "store_api", DEFAULT_STORE_API)


def get_schedule(db: Session) -> dict[str, Any]:
    return get_setting(db, "schedule", DEFAULT_SCHEDULE)


def get_email(db: Session) -> dict[str, Any]:
    return get_setting(db, "email", DEFAULT_EMAIL)


def get_price_rule(db: Session) -> dict[str, Any]:
    return get_setting(db, "price_rule", DEFAULT_PRICE_RULE)


def seed_defaults(db: Session) -> None:
    """Ensure four role-aware sources and default settings exist."""
    for key, default in (
        ("store_api", DEFAULT_STORE_API),
        ("schedule", DEFAULT_SCHEDULE),
        ("email", DEFAULT_EMAIL),
        ("price_rule", DEFAULT_PRICE_RULE),
    ):
        existing = db.get(AppSetting, key)
        if existing is None:
            db.add(AppSetting(key=key, value=dict(default)))
        elif key == "store_api":
            # Merge new stock/content keys without wiping user values
            merged = dict(default)
            merged.update(dict(existing.value or {}))
            existing.value = merged

    for spec in DEFAULT_SOURCES:
        existing = db.query(Source).filter_by(slot=spec["slot"]).one_or_none()
        if existing is None:
            db.add(
                Source(
                    slot=spec["slot"],
                    name=spec["name"],
                    role=spec["role"],
                    enabled=False,
                    currency="BDT",
                    number_format=spec.get("number_format", "en"),
                )
            )
        else:
            if not existing.role:
                existing.role = spec["role"]
            # Upgrade legacy Source A/B names only when still default placeholders
            if existing.name in ("Source A", "Source B", ""):
                existing.name = spec["name"]
                existing.role = spec["role"]
    db.commit()
