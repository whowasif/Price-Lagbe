"""Environment settings (.env)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.paths import data_dir, is_frozen

BASE_DIR = Path(__file__).resolve().parent.parent
# The installed program never reads a .env file (it could pick up a developer's
# settings from whatever folder it was started in); it uses its own data folder.
_ENV_FILE = None if is_frozen() else BASE_DIR / ".env"
if _ENV_FILE:
    load_dotenv(_ENV_FILE)


def _default_db() -> str:
    return "sqlite:///" + (data_dir() / "price_sync.db").as_posix()


class EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    database_url: str = Field(default_factory=_default_db)
    store_api_token: str = ""
    app_port: int = 8741


@lru_cache
def get_env() -> EnvSettings:
    return EnvSettings()
