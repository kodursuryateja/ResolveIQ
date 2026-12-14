"""Cloud deployment configuration regressions.

These tests pin the pieces that make the free-tier Render + Neon deployment
durable: PostgreSQL-backed LangGraph checkpoints, a PostgreSQL-compatible DSN,
and a low-memory vector backend that needs no persistent disk.
"""

from __future__ import annotations

from app.agents import graph as graph_module
from app.config import Settings, settings
from app.knowledge.store import VectorStore


def test_neon_url_selects_the_installed_psycopg_driver() -> None:
    configured = Settings(
        database_url="postgresql://user:secret@ep-x-pooler.aws.neon.tech/neondb?sslmode=require"
    )
    assert configured.database_url == (
        "postgresql+psycopg://user:secret@ep-x-pooler.aws.neon.tech/neondb?sslmode=require"
    )


def test_postgres_dsn_strips_sqlalchemy_driver(monkeypatch) -> None:
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+psycopg://user:secret@ep-cool.neon.tech/neondb?sslmode=require",
    )
    assert (
        graph_module.postgres_checkpoint_dsn()
        == "postgresql://user:secret@ep-cool.neon.tech/neondb?sslmode=require"
    )


def test_plain_postgres_url_is_accepted(monkeypatch) -> None:
    monkeypatch.setattr(settings, "database_url", "postgres://user:secret@host/db")
    assert graph_module.postgres_checkpoint_dsn() == "postgresql://user:secret@host/db"


def test_auto_backend_follows_the_database_url(monkeypatch) -> None:
    monkeypatch.setattr(settings, "checkpoint_backend", "auto")
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://u:p@h/db")
    assert graph_module.using_postgres_checkpoints() is True
    monkeypatch.setattr(settings, "database_url", "sqlite:///tmp/test.db")
    assert graph_module.using_postgres_checkpoints() is False


def test_explicit_sqlite_backend_keeps_sqlite_checkpoints(monkeypatch) -> None:
    monkeypatch.setattr(settings, "checkpoint_backend", "sqlite")
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://u:p@h/db")
    assert graph_module.using_postgres_checkpoints() is False


def test_checkpoint_setup_is_a_noop_for_sqlite(monkeypatch) -> None:
    monkeypatch.setattr(settings, "checkpoint_backend", "sqlite")
    graph_module.setup_checkpoint_tables()  # must not open a PostgreSQL pool


def test_configured_sqlite_cosine_store_never_initialises_chroma(monkeypatch) -> None:
    monkeypatch.setattr(settings, "knowledge_backend", "sqlite-cosine")
    store = VectorStore()
    assert store.backend == "sqlite-cosine"
    assert store._client is None
    assert store._collection is None
