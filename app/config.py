"""Environment and default application settings."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


DEFAULT_STORE_API = {
    "enabled": False,
    "base_url": "",
    "auth_type": "none",
    "header_name": "Authorization",
    "token_env": "STORE_API_TOKEN",
    "list_method": "GET",
    "list_path": "/products",
    "list_json_path": "products",
    "map_code": "sku",
    "map_name": "name",
    "map_price": "price",
    "map_cost": "cost",
    "map_external_id": "id",
    "update_method": "PUT",
    "update_path": "/products/{external_id}/price",
    "update_body": '{"price": {price}}',
    "create_method": "POST",
    "create_path": "/products",
    "create_body": (
        '{"name": "{name}", "price": {price}, "sku": "{product_code}", '
        '"mpn": "{mpn}", "image": "{image}", "category": "{category}", '
        '"source_url": "{source_url}", "specs": "{specs}"}'
    ),
    "stock_method": "PUT",
    "stock_path": "/products/{external_id}/stock",
    "stock_body": '{"in_stock": {in_stock}}',
    "content_method": "PUT",
    "content_path": "/products/{external_id}",
    "content_body": (
        '{"name": "{name}", "image": "{image}", "specs": "{specs}", '
        '"source_url": "{source_url}"}'
    ),
}

DEFAULT_SCHEDULE = {
    "weekday": "sun",
    "hour": 2,
    "minute": 0,
    "timezone": "Asia/Dhaka",
}

DEFAULT_EMAIL = {
    "enabled": False,
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password_env": "SMTP_PASSWORD",
    "from_address": "",
    "to_address": "",
    "use_tls": True,
}

DEFAULT_PRICE_RULE = {
    "min_price_minor": None,
    "margin_percent": None,
    "ignore_delta_minor": 1,
    "currency": "BDT",
}

# Seeded source defaults (selectors empty — fill in admin without rebuild)
DEFAULT_SOURCES = (
    {
        "slot": "a",
        "name": "StarTech",
        "role": "price_peer",
        "number_format": "en",
    },
    {
        "slot": "b",
        "name": "Ryans",
        "role": "price_peer",
        "number_format": "en",
    },
    {
        "slot": "c",
        "name": "Global Brand",
        "role": "discovery",
        "number_format": "en",
    },
    {
        "slot": "d",
        "name": "Smart Technologies",
        "role": "discovery",
        "number_format": "en",
    },
)


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = (
        "postgresql+psycopg2://postgres:postgres@localhost:5432/price_sync"
    )
    store_api_token: str = ""
    smtp_password: str = ""
    app_port: int = 8741
    demo_base_url: str = "http://127.0.0.1:8741"


@lru_cache
def get_env() -> EnvSettings:
    return EnvSettings()


def getenv_token(env_name: str) -> str:
    return os.environ.get(env_name, "") or ""
