"""Widen investigations.resolution_status for explicit outcome labels.

The execution path can produce ``mitigated_pending_business_verification``
(37 characters) which did not fit in the original VARCHAR(32). On PostgreSQL
the write failed after the tool result was already obtained, leaving the
execution record in ``running``. The column is widened here; the execution node
also persists failures defensively.

Revision ID: 0003_resolution_status_width
Revises: 0002_legacy_reconcile
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_resolution_status_width"
down_revision = "0002_legacy_reconcile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "investigations",
            "resolution_status",
            existing_type=sa.String(32),
            type_=sa.String(64),
            existing_nullable=False,
        )
    else:  # pragma: no cover - SQLite legacy/dev databases
        with op.batch_alter_table("investigations") as batch:
            batch.alter_column(
                "resolution_status",
                existing_type=sa.String(32),
                type_=sa.String(64),
                existing_nullable=False,
            )


def downgrade() -> None:
    op.execute(
        "UPDATE investigations SET resolution_status = 'unresolved' "
        "WHERE length(resolution_status) > 32"
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "investigations",
            "resolution_status",
            existing_type=sa.String(64),
            type_=sa.String(32),
            existing_nullable=False,
        )
    else:  # pragma: no cover
        with op.batch_alter_table("investigations") as batch:
            batch.alter_column(
                "resolution_status",
                existing_type=sa.String(64),
                type_=sa.String(32),
                existing_nullable=False,
            )
