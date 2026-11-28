from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_monitoring_delivery"
down_revision: str | None = "0006_monitoring_scenarios"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "monitoring_outbox", sa.Column("attempts", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("monitoring_outbox", sa.Column("next_attempt_at", sa.DateTime(timezone=True)))
    op.add_column("monitoring_outbox", sa.Column("published_until", sa.DateTime(timezone=True)))
    op.create_table(
        "monitoring_processing_errors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "raw_id", sa.Integer(), sa.ForeignKey("monitoring_raw_events.id"), nullable=False
        ),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error_type", sa.String(128), nullable=False),
        sa.Column("terminal", sa.Boolean(), nullable=False),
    )
    op.create_index(
        "ix_monitoring_processing_errors_raw_id", "monitoring_processing_errors", ["raw_id"]
    )


def downgrade() -> None:
    op.drop_table("monitoring_processing_errors")
    op.drop_column("monitoring_outbox", "published_until")
    op.drop_column("monitoring_outbox", "next_attempt_at")
    op.drop_column("monitoring_outbox", "attempts")
