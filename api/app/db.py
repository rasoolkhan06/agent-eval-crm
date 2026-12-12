"""Database engine and session setup.

Postgres in docker-compose; SQLite works for tests and quick local runs.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./sandbox.db")


def make_engine(url: str = DATABASE_URL):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        enforce_sqlite_foreign_keys(engine)
    return engine


def enforce_sqlite_foreign_keys(engine) -> None:
    """SQLite ignores foreign keys unless asked, per connection. Without this, tests
    on SQLite pass inserts that Postgres rejects."""

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For code outside FastAPI's DI (MCP tools, startup)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
