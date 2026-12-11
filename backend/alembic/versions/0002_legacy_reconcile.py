"""Reconcile pre-Alembic schemas with the current model metadata.

Databases created by Phase 1/2 with ``Base.metadata.create_all`` gained new
columns through the idempotent helper, but ``create_all`` never adds indexes,
foreign keys or stricter nullability to an existing table. This revision closes
that gap.

Every operation is guarded by introspection, so on a database created by the
baseline revision (which already contains these objects) the revision is a
no-op. It is therefore safe both for existing installations stamped at the
baseline and for fresh installs.

Revision ID: 0002_legacy_reconcile
Revises: 0001_baseline
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_legacy_reconcile"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("ix_users_org_id", "users", ["org_id"]),
    ("ix_users_role", "users", ["role"]),
    ("ix_users_vendor_id", "users", ["vendor_id"]),
    ("ix_investigations_org_id", "investigations", ["org_id"]),
    ("ix_investigations_assigned_to", "investigations", ["assigned_to"]),
    ("ix_investigations_assigned_vendor_id", "investigations", ["assigned_vendor_id"]),
    ("ix_investigations_lifecycle_status", "investigations", ["lifecycle_status"]),
    ("ix_investigations_priority", "investigations", ["priority"]),
    ("ix_knowledge_documents_org_id", "knowledge_documents", ["org_id"]),
    ("ix_knowledge_documents_visibility", "knowledge_documents", ["visibility"]),
    ("ix_approvals_org_id", "approvals", ["org_id"]),
    ("ix_audit_logs_org_id", "audit_logs", ["org_id"]),
    ("ix_evaluation_runs_org_id", "evaluation_runs", ["org_id"]),
]

FOREIGN_KEYS: list[tuple[str, str]] = [
    ("users", "org_id"),
    ("investigations", "org_id"),
    ("knowledge_documents", "org_id"),
]

# table, column, SQL default used to backfill before enforcing NOT NULL
NOT_NULL: list[tuple[str, str, str]] = [
    ("users", "role_status", "'approved'"),
    ("users", "verification_status", "'verified'"),
    ("users", "is_demo", "FALSE"),
    ("users", "must_change_password", "FALSE"),
    ("users", "token_version", "0"),
    ("investigations", "lifecycle_status", "'submitted'"),
    ("investigations", "priority", "'medium'"),
    ("investigations", "request_type", "'incident'"),
    ("investigations", "customer_visible", "TRUE"),
    ("knowledge_documents", "visibility", "'org'"),
]

TIMESTAMPTZ_COLUMNS: list[tuple[str, str]] = [
    ("investigations", "closed_at"),
    ("users", "last_login_at"),
]


def _columns(table: str) -> dict[str, dict]:
    return {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns(table)}


def _has_index(table: str, name: str) -> bool:
    return any(ix.get("name") == name for ix in sa.inspect(op.get_bind()).get_indexes(table))


def _has_fk(table: str, column: str) -> bool:
    return any(
        fk.get("constrained_columns") == [column] and fk.get("referred_table") == "organizations"
        for fk in sa.inspect(op.get_bind()).get_foreign_keys(table)
    )


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    for name, table, columns in INDEXES:
        if not _has_index(table, name):
            op.create_index(name, table, columns)

    for table, column in FOREIGN_KEYS:
        if not _has_fk(table, column):
            op.create_foreign_key(f"{table}_{column}_fkey", table, "organizations", [column], ["id"])

    # JSON conversion must happen before the NOT NULL constraint.
    if "allowed_roles" in _columns("knowledge_documents") and not isinstance(
        _columns("knowledge_documents")["allowed_roles"]["type"], sa.JSON
    ):
        op.execute("UPDATE knowledge_documents SET allowed_roles = '[]' WHERE allowed_roles IS NULL")
        if dialect == "postgresql":
            # The legacy column carries a text DEFAULT which blocks the cast.
            op.execute("ALTER TABLE knowledge_documents ALTER COLUMN allowed_roles DROP DEFAULT")
            op.execute(
                "ALTER TABLE knowledge_documents ALTER COLUMN allowed_roles TYPE JSON USING allowed_roles::json"
            )
        else:  # pragma: no cover - SQLite legacy only
            with op.batch_alter_table("knowledge_documents") as batch:
                batch.alter_column("allowed_roles", type_=sa.JSON())

    for table, column, default in NOT_NULL:
        columns = _columns(table)
        if column not in columns:
            continue
        if columns[column]["nullable"]:
            op.execute(f"UPDATE {table} SET {column} = {default} WHERE {column} IS NULL")
            if dialect == "postgresql":
                op.alter_column(table, column, nullable=False)
            else:  # pragma: no cover - SQLite legacy only
                with op.batch_alter_table(table) as batch:
                    batch.alter_column(column, nullable=False)

    if "allowed_roles" in _columns("knowledge_documents") and _columns("knowledge_documents")[
        "allowed_roles"
    ]["nullable"]:
        if dialect == "postgresql":
            op.alter_column("knowledge_documents", "allowed_roles", nullable=False)
        else:  # pragma: no cover
            with op.batch_alter_table("knowledge_documents") as batch:
                batch.alter_column("allowed_roles", nullable=False)

    if dialect == "postgresql":
        for table, column in TIMESTAMPTZ_COLUMNS:
            info = _columns(table).get(column)
            if info is not None and not getattr(info["type"], "timezone", False):
                op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE TIMESTAMP WITH TIME ZONE")
    else:  # pragma: no cover - SQLite stores timestamps as text already
        pass


def downgrade() -> None:
    # Reconciliation is additive; dropping the indexes/FKs would reintroduce the
    # drift without any functional benefit. Downgrade is intentionally a no-op.
    pass
