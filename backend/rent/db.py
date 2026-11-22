"""Database engine + session. SQLite by default, any SQLAlchemy URL works (e.g. Postgres)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import JSON, DateTime, TypeDecorator, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Stored as UTC, always returned timezone-aware (SQLite has no timezone support)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, datetime):
            value = (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
            if dialect.name == "sqlite":
                value = value.replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if isinstance(value, datetime) and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON, datetime: UTCDateTime}


_settings = get_settings()
_url = _settings.resolved_database_url
_is_sqlite = _url.startswith("sqlite")

if _is_sqlite:
    engine = create_engine(_url, connect_args={"check_same_thread": False, "timeout": 30})
else:  # PostgreSQL: a real connection pool for many concurrent users
    engine = create_engine(
        _url, pool_pre_ping=True, pool_size=_settings.db_pool_size, max_overflow=_settings.db_pool_size * 2,
        pool_recycle=1800,
    )

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
        # let SQLAlchemy control transactions (needed for SAVEPOINT / begin_nested)
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()

    @event.listens_for(engine, "begin")
    def _sqlite_begin(conn):  # pragma: no cover - trivial
        # In WAL mode a transaction that started by reading can't upgrade to a write once another
        # connection has written meanwhile ("database is locked", immediately, whatever the timeout).
        # Requests that change data therefore take the write lock up front and simply queue.
        conn.exec_driver_sql("BEGIN IMMEDIATE" if conn.get_execution_options().get("sqlite_immediate") else "BEGIN")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
# sessions for writing requests (SQLite only; PostgreSQL handles concurrent writers itself)
_write_engine = engine.execution_options(sqlite_immediate=True) if _is_sqlite else engine
write_engine = _write_engine


def writes(endpoint):
    """Mark a GET endpoint that changes data (the extension's poll): it takes the write lock up front, like a POST."""
    endpoint.rent_writes = True
    return endpoint


def is_sqlite_reader(db: Session) -> bool:
    """A SQLite session opened for a reading request: it can't safely turn into a write (see `_sqlite_begin`)."""
    return _is_sqlite and not db.get_bind().get_execution_options().get("sqlite_immediate")


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    from .migrate import upgrade

    upgrade(engine)  # create new tables + add new columns to existing ones
    from .migrate import backfill

    backfill()


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency."""
    reading = request.method in ("GET", "HEAD", "OPTIONS") and not getattr(request.scope.get("endpoint"), "rent_writes", False)
    db = SessionLocal() if reading else SessionLocal(bind=_write_engine)
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """For worker code: commit on success, rollback on error."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
