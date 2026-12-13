"""Idempotent schema migration for existing installations.

Phase 1 used ``create_all`` only.  Phase 2 adds tenant columns and new tables.
New tables are created by ``create_all``; this module adds missing columns to
pre-existing tables and backfills tenant identifiers without deleting data.

It is deliberately dependency-free (no Alembic runtime requirement) and works
for both SQLite and PostgreSQL.  For a mature deployment, replace it with
Alembic revisions; the statements here map one-to-one.
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text

from .db import Base, engine

logger = logging.getLogger("resolveiq.migrations")

_COLUMNS: dict[str, dict[str, str]] = {
    "users": {
        "org_id": "VARCHAR(32)",
        "vendor_id": "VARCHAR(32)",
        "title": "VARCHAR(160)",
        "job_title_id": "VARCHAR(64)",
        "requested_role": "VARCHAR(32)",
        "role_status": "VARCHAR(24) DEFAULT 'approved'",
        "verification_status": "VARCHAR(24) DEFAULT 'verified'",
        "phone": "VARCHAR(40)",
        "timezone": "VARCHAR(64)",
        "is_demo": "BOOLEAN DEFAULT FALSE",
        "must_change_password": "BOOLEAN DEFAULT FALSE",
        "token_version": "INTEGER DEFAULT 0",
        "last_login_at": "TIMESTAMP",
    },
    "investigations": {
        "org_id": "VARCHAR(32)",
        "assigned_to": "VARCHAR(32)",
        "assigned_vendor_id": "VARCHAR(32)",
        "lifecycle_status": "VARCHAR(32) DEFAULT 'submitted'",
        "priority": "VARCHAR(16) DEFAULT 'medium'",
        "request_type": "VARCHAR(32) DEFAULT 'incident'",
        "customer_visible": "BOOLEAN DEFAULT TRUE",
        "closed_at": "TIMESTAMP",
    },
    "knowledge_documents": {
        "org_id": "VARCHAR(32)",
        "visibility": "VARCHAR(24) DEFAULT 'org'",
        "allowed_roles": "TEXT DEFAULT '[]'",
    },
    "approvals": {"org_id": "VARCHAR(32)"},
    "notifications": {
        "approval_id": "VARCHAR(32)",
        "request_id": "VARCHAR(32)",
        "request_title": "VARCHAR(240)",
        "decision": "VARCHAR(24)",
        "actor_name": "VARCHAR(160)",
        "decision_note": "TEXT",
        "request_status": "VARCHAR(32)",
        "dedupe_key": "VARCHAR(128)",
    },
    "audit_logs": {"org_id": "VARCHAR(32)"},
    "evaluation_runs": {"org_id": "VARCHAR(32)"},
}

_DEFAULT_ORG_ID = "org_northwind"

# Titles that older deterministic runs could emit before the interpretation
# rules were made specific. Repairing them is idempotent and preserves the row.
_PLACEHOLDER_TITLES = (
    "Unspecified service disruption",
    "Unspecified service degradation",
)


def _add_missing_columns() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _COLUMNS.items():
            if table not in existing_tables:
                continue
            present = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name in present:
                    continue
                try:
                    # A savepoint keeps PostgreSQL usable when one dialect-specific
                    # ALTER fails; without it the whole migration transaction aborts.
                    with conn.begin_nested():
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    logger.info("added column %s.%s", table, name)
                except Exception as exc:  # pragma: no cover - dialect detail
                    logger.warning("could not add %s.%s: %s", table, name, exc)


def _backfill() -> None:
    with engine.begin() as conn:
        # Default tenant for pre-Phase-2 data.
        conn.execute(
            text(
                "INSERT INTO organizations (id, name, slug, registration_code, plan_code, status, is_demo, created_at, updated_at) "
                "SELECT CAST(:id AS TEXT), CAST(:name AS TEXT), CAST(:slug AS TEXT), CAST(:code AS TEXT), "
                "'enterprise-demo', 'active', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP "
                "WHERE NOT EXISTS (SELECT 1 FROM organizations WHERE id = CAST(:id AS TEXT))"
            ),
            {
                "id": _DEFAULT_ORG_ID,
                "name": "Northwind Retail",
                "slug": "northwind",
                "code": "RESOLVEIQ-NORTHWIND",
            },
        )
        tables = {c["name"] for c in inspect(engine).get_columns("users")}
        if "org_id" in tables:
            conn.execute(
                text("UPDATE users SET org_id = :org WHERE org_id IS NULL"),
                {"org": _DEFAULT_ORG_ID},
            )
        if "requested_role" in tables:
            # Existing accounts already hold their assigned role; do not turn them
            # into pending requests during an upgrade.
            conn.execute(
                text(
                    "UPDATE users SET requested_role = role, role_status = 'approved', "
                    "verification_status = 'verified' WHERE requested_role IS NULL"
                )
            )
        inv_tables = {c["name"] for c in inspect(engine).get_columns("investigations")}
        if "org_id" in inv_tables:
            conn.execute(
                text(
                    "UPDATE investigations SET org_id = COALESCE("
                    "(SELECT u.org_id FROM users u WHERE u.id = investigations.created_by), :org) "
                    "WHERE org_id IS NULL"
                ),
                {"org": _DEFAULT_ORG_ID},
            )
        if "lifecycle_status" in inv_tables:
            conn.execute(
                text(
                    "UPDATE investigations SET lifecycle_status = CASE "
                    "WHEN status IN ('completed','partially_completed') THEN 'resolved' "
                    "WHEN status = 'awaiting_approval' THEN 'awaiting_approval' "
                    "WHEN status IN ('awaiting_clarification','needs_clarification') THEN 'awaiting_customer' "
                    "WHEN status = 'failed' THEN 'failed' "
                    "WHEN status = 'cancelled' THEN 'closed' "
                    "ELSE 'in_progress' END "
                    "WHERE lifecycle_status IS NULL OR lifecycle_status = 'submitted'"
                )
            )
        approval_cols = {c["name"] for c in inspect(engine).get_columns("approvals")}
        if "org_id" in approval_cols:
            conn.execute(
                text(
                    "UPDATE approvals SET org_id = "
                    "(SELECT i.org_id FROM investigations i WHERE i.id = approvals.investigation_id) "
                    "WHERE org_id IS NULL"
                )
            )
        # Older builds copied the execution outcome onto the decision row. The
        # decision is immutable and must stay "approved"; execution state is
        # recorded on the execution row instead.
        conn.execute(
            text(
                "UPDATE approvals SET status = 'approved' "
                "WHERE decided_at IS NOT NULL "
                "AND status IN ('executed', 'demo_only', 'unknown', 'failed')"
            )
        )
        kb_cols = {c["name"] for c in inspect(engine).get_columns("knowledge_documents")}
        if "visibility" in kb_cols:
            conn.execute(
                text(
                    "UPDATE knowledge_documents SET visibility = CASE WHEN is_seed = TRUE THEN 'public' ELSE 'org' END "
                    "WHERE visibility IS NULL OR visibility = ''"
                )
            )
            if "org_id" in kb_cols:
                conn.execute(
                    text("UPDATE knowledge_documents SET org_id = NULL WHERE is_seed = TRUE")
                )
        audit_cols = {c["name"] for c in inspect(engine).get_columns("audit_logs")}
        if "org_id" in audit_cols:
            conn.execute(
                text(
                    "UPDATE audit_logs SET org_id = "
                    "(SELECT u.org_id FROM users u WHERE u.email = audit_logs.actor LIMIT 1) "
                    "WHERE org_id IS NULL"
                )
            )
        eval_cols = {c["name"] for c in inspect(engine).get_columns("evaluation_runs")}
        if "org_id" in eval_cols:
            conn.execute(
                text(
                    "UPDATE evaluation_runs SET org_id = "
                    "(SELECT u.org_id FROM users u WHERE u.id = evaluation_runs.triggered_by LIMIT 1) "
                    "WHERE org_id IS NULL"
                )
            )


def _repair_placeholder_titles() -> None:
    """Replace legacy placeholder titles with a title derived from the request.

    The text was persisted by an older fallback implementation; the underlying
    request is unchanged, so a deterministic re-derivation is safe, idempotent
    and avoids showing "Unspecified service disruption" to reviewers.
    """
    from .agents import fallback
    from .db import SessionLocal
    from .models import Investigation

    with SessionLocal() as session:
        rows = list(
            session.query(Investigation)
            .filter(Investigation.title.in_(_PLACEHOLDER_TITLES))
            .all()
        )
        repaired = 0
        for inv in rows:
            try:
                interpretation = fallback.interpret(
                    inv.request or "",
                    inv.business_context,
                    list(inv.affected_services or []),
                )
            except Exception:  # pragma: no cover - defensive
                continue
            if not interpretation.title or interpretation.title in _PLACEHOLDER_TITLES:
                continue
            inv.title = interpretation.title
            if isinstance(inv.interpretation, dict):
                inv.interpretation = {**inv.interpretation, "title": interpretation.title}
            session.add(inv)
            repaired += 1
        if repaired:
            session.commit()
            logger.info("repaired %s placeholder investigation title(s)", repaired)


def migrate() -> None:
    """Create new tables, add missing columns and backfill tenant data."""
    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
    try:
        _backfill()
    except Exception:  # pragma: no cover - never block startup on backfill
        logger.exception("schema backfill failed; existing rows may need manual attention")
    try:
        _repair_placeholder_titles()
    except Exception:  # pragma: no cover - never block startup on data repair
        logger.exception("placeholder title repair failed")
