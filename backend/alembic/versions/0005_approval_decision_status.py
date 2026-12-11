"""Keep the approval decision immutable.

Older builds wrote the execution outcome back onto ``approvals.status``, which
made Approval History show labels such as ``demo_only`` instead of the human
decision. The decision column now permanently holds ``approved``; execution
results stay on the execution record and the investigation lifecycle.

Revision ID: 0005_approval_decision_status
Revises: 0004_notification_decision
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_approval_decision_status"
down_revision = "0004_notification_decision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("approvals")}
    if "status" not in columns or "decided_at" not in columns:
        return
    op.execute(
        sa.text(
            "UPDATE approvals SET status = 'approved' "
            "WHERE decided_at IS NOT NULL "
            "AND status IN ('executed', 'demo_only', 'unknown', 'failed')"
        )
    )


def downgrade() -> None:
    # The normalisation is intentionally lossless for the decision: the
    # execution outcome remains available on the execution record, so there is
    # nothing to restore.
    pass
