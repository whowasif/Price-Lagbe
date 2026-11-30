"""Shared pytest fixtures — SQLite in-memory / temp file for isolation."""

from __future__ import annotations

import os

import pytest
from sqlalchemy.orm import sessionmaker

# Use SQLite for tests before app imports bind to Postgres
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")


@pytest.fixture()
def db_session():
    from app.db import Base, reset_engine
    from app import models  # noqa: F401
    from app.settings_store import seed_defaults

    reset_engine("sqlite:///:memory:")
    from app import db as dbmod

    Base.metadata.create_all(bind=dbmod.engine)
    Session = sessionmaker(bind=dbmod.engine, autoflush=False, autocommit=False)
    session = Session()
    seed_defaults(session)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=dbmod.engine)
