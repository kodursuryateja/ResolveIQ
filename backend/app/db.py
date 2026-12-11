"""SQLAlchemy engine/session wiring.

SQLite for the local MVP, PostgreSQL for production — the models deliberately
avoid SQLite-only types so the same schema works on both.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import logging

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

logger = logging.getLogger("resolveiq.db")

_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    echo=settings.sql_echo,
    pool_pre_ping=True,
    connect_args=_connect_args,
)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver detail
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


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
    """Context manager for background workers (agent runtime)."""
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
    from . import models  # noqa: F401  (register mappers)

    from .migrations import migrate
    from .schema_migrations import upgrade_schema

    try:
        result = upgrade_schema()
        logger.info("schema: %s", result)
    except Exception:  # pragma: no cover - defensive, never block startup
        logger.exception("Alembic upgrade failed; falling back to the legacy helper")
        migrate()
        return

    # Backfill and create any table a legacy helper knows about but the
    # revision history does not (idempotent, cheap, and safe to run always).
    migrate()

    from .repair import repair_shared_checkpoint_threads

    try:
        repair_shared_checkpoint_threads()
    except Exception:  # pragma: no cover - never block startup on a repair
        logger.exception("startup repair failed")
