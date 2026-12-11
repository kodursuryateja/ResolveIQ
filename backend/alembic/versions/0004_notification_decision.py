"""Persist approval-decision metadata on notifications.

A notification must remain meaningful for an offline recipient, so the request
and approval identifiers, decision, approver name, reason and request status are
stored with the row. A per-recipient dedupe key prevents a retried decision from
creating a second notification.

Revision ID: 0004_notification_decision
Revises: 0003_resolution_status_width
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_notification_decision"
down_revision = "0003_resolution_status_width"
branch_labels = None
depends_on = None

COLUMNS: list[tuple[str, sa.types.TypeEngine]] = [
    ("approval_id", sa.String(32)),
    ("request_id", sa.String(32)),
    ("request_title", sa.String(240)),
    ("decision", sa.String(24)),
    ("actor_name", sa.String(160)),
    ("decision_note", sa.Text()),
    ("request_status", sa.String(32)),
    ("dedupe_key", sa.String(128)),
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    present = {c["name"] for c in inspector.get_columns("notifications")}
    for name, type_ in COLUMNS:
        if name in present:
            continue
        op.add_column("notifications", sa.Column(name, type_, nullable=True))

    # SQLite cannot add a table constraint to an existing table, but a unique
    # index provides the same guarantee on both SQLite and PostgreSQL.
    indexes = {idx["name"] for idx in inspector.get_indexes("notifications")}
    if "uq_notification_dedupe" not in indexes:
        op.create_index(
            "uq_notification_dedupe",
            "notifications",
            ["user_id", "dedupe_key"],
            unique=True,
        )
    if "ix_notifications_approval_id" not in indexes:
        op.create_index(
            "ix_notifications_approval_id", "notifications", ["approval_id"], unique=False
        )
    if "ix_notifications_request_id" not in indexes:
        op.create_index(
            "ix_notifications_request_id", "notifications", ["request_id"], unique=False
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {idx["name"] for idx in inspector.get_indexes("notifications")}
    for name in (
        "uq_notification_dedupe",
        "ix_notifications_approval_id",
        "ix_notifications_request_id",
    ):
        if name in indexes:
            op.drop_index(name, table_name="notifications")
    present = {c["name"] for c in inspector.get_columns("notifications")}
    for name, _ in reversed(COLUMNS):
        if name in present:
            op.drop_column("notifications", name)
