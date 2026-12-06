"""Settings kept in the app_settings table."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models import AppSetting

DEFAULT_WEBSITE = {
    "base_url": "https://missolution.com.bd",
    "token_env": "STORE_API_TOKEN",
}

DEFAULT_SHOPS = {
    "startech": {"name": "StarTech", "enabled": True, "delay_s": 1.0},
    "ryans": {
        "name": "Ryans",
        "enabled": False,
        "note": "Ryans blocks automatic reading (Cloudflare), so it can't be used.",
    },
}

_DEFAULT_PAGES = json.loads((Path(__file__).parent / "default_pages.json").read_text(encoding="utf-8"))


def get_setting(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(AppSetting, key)
    if row is None or row.value is None:
        return copy.deepcopy(default)
    return copy.deepcopy(row.value)


def set_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()


def get_website(db: Session) -> dict:
    value = get_setting(db, "website", {}) or {}
    return {**DEFAULT_WEBSITE, **{k: v for k, v in value.items() if v}}


def get_shops(db: Session) -> dict:
    return copy.deepcopy(DEFAULT_SHOPS)


def get_pages(db: Session) -> dict[str, dict[str, str]]:
    """shop -> {website category id (str) -> shop category page URL}."""
    value = get_setting(db, "shop_pages", None)
    if not value:
        return copy.deepcopy(_DEFAULT_PAGES)
    return value


def get_categories(db: Session) -> list[dict]:
    """Website categories as last read from the website (id, parent_id, name)."""
    return (get_setting(db, "website_categories", {}) or {}).get("items", [])


def save_categories(db: Session, items: list[dict]) -> None:
    keep = [
        {
            "id": int(c["id"]),
            "parent_id": int(c["parent_id"]) if c.get("parent_id") else None,
            "name": str(c.get("name") or ""),
            "display_order": int(c.get("display_order") or 0),
        }
        for c in items
        if c.get("id")
    ]
    set_setting(
        db,
        "website_categories",
        {"items": keep, "read_at": datetime.now(timezone.utc).isoformat()},
    )
