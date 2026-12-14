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

_is_sqlite = settings.database_url.startswith("sqlite")
_connect_args = (
    {"check_same_thread": False}
    if _is_sqlite
    # Neon's pooled endpoint runs PgBouncer in transaction mode; disable
    # psycopg's named prepared statements so connections can move between
    # server sessions safely. The direct endpoint accepts this too.
    else {"prepare_threshold": 0}
)

_engine_options: dict = {
    "echo": settings.sql_echo,
    "pool_pre_ping": True,
    "connect_args": _connect_args,
}
if not _is_sqlite:
    # Managed PostgreSQL (Neon) closes idle connections on autosuspend; a
    # bounded pool with pre-ping and periodic recycling reconnects cleanly and
    # keeps the total connection count well inside the free-tier limit.
    _engine_options.update(pool_size=5, max_overflow=5, pool_recycle=1800, pool_timeout=30)

engine = create_engine(settings.database_url, **_engine_options)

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
