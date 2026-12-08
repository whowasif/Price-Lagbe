"""SQLAlchemy engine and session helpers."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_env


class Base(DeclarativeBase):
    pass


def _make_engine():
    url = get_env().database_url
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def reset_engine(database_url: str | None = None) -> None:
    """Rebuild engine/session for tests."""
    global engine, SessionLocal
    from app.config import get_env as _ge

    if database_url:
        _ge.cache_clear()
        import os

        os.environ["DATABASE_URL"] = database_url
    engine = _make_engine()
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.bind = engine


def upgrade_schema(bind=None) -> None:
    """Add columns that newer versions need to an existing database (SQLite has no migrations here)."""
    from sqlalchemy import inspect, text

    bind = bind or engine
    insp = inspect(bind)
    if "jobs" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("jobs")}
    with bind.begin() as conn:
        if "state" not in cols:
            conn.execute(text("ALTER TABLE jobs ADD COLUMN state JSON"))
