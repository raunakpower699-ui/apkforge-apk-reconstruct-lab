"""Database engine, session factory and schema bootstrap.

SQLite is the default for local development; PostgreSQL is used in production by
pointing DATABASE_URL at it. Both backends go through the same SQLAlchemy layer,
so no route or pipeline code depends on which one is active.
"""
from __future__ import annotations

import contextlib
import os
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver level
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextlib.contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create the schema and record the migration version.

    migrations/ holds ordered .sql files for production PostgreSQL upgrades; the
    bootstrap path here creates the schema from the ORM metadata and stamps the
    current version so the migration runner knows where it stands.
    """
    from . import models  # noqa: F401  (register mappers)

    Base.metadata.create_all(bind=engine)
    stamp = os.path.join(os.path.dirname(__file__), "migrations", "schema_version.txt")
    version = "1"
    if os.path.exists(stamp):
        with open(stamp, encoding="utf-8") as fh:
            version = fh.read().strip() or "1"
    with engine.begin() as conn:
        from sqlalchemy import text

        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations "
                "(version VARCHAR(32) PRIMARY KEY, applied_at VARCHAR(40) NOT NULL)"
            )
        )
        existing = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        if not existing:
            from datetime import datetime, timezone

            conn.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :t)"),
                {"v": version, "t": datetime.now(timezone.utc).isoformat()},
            )
