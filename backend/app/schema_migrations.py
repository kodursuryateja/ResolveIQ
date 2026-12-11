"""Versioned schema management (Alembic) with a safe legacy path.

Two kinds of database exist:

* **Fresh** – no application tables. Alembic runs the baseline revision and
  creates the schema exactly as the models define it.
* **Legacy** – tables created by earlier phases with ``create_all`` and no
  ``alembic_version`` table. The idempotent helper in ``app.migrations`` first
  normalises columns and backfills tenant data, then the schema is stamped at the
  baseline revision so later revisions apply incrementally.

``alembic upgrade head`` is therefore always the authoritative way to evolve the
schema; the legacy helper remains a one-time bridge and a safety net.
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from .config import settings
from .db import Base, engine

logger = logging.getLogger("resolveiq.schema")

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASELINE_REVISION = "0001_baseline"


def _alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    # Do not let Alembic reconfigure the application's logging.
    cfg.attributes["configure_logger"] = False
    return cfg


def current_revision() -> str | None:
    with engine.connect() as conn:
        inspector = inspect(conn)
        if "alembic_version" not in inspector.get_table_names():
            return None
        row = conn.exec_driver_sql("SELECT version_num FROM alembic_version").first()
        return row[0] if row else None


def upgrade_schema() -> str:
    """Bring the database to the latest revision. Returns a log-friendly result."""
    if not settings.run_migrations_on_startup:
        return "skipped (RUN_MIGRATIONS_ON_STARTUP=false)"

    managed = set(Base.metadata.tables)
    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())

    cfg = _alembic_config()

    if "alembic_version" not in tables and managed & tables:
        # Legacy schema: normalise with the idempotent helper, then stamp.
        from .migrations import migrate as legacy_migrate

        legacy_migrate()
        command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")
        revision = current_revision()
        logger.info("legacy schema normalised, stamped at %s, now at %s", BASELINE_REVISION, revision)
        return f"stamped legacy schema at {BASELINE_REVISION}"

    command.upgrade(cfg, "head")
    revision = current_revision()
    logger.info("schema at revision %s", revision)
    return f"upgraded to {revision}"
