from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_monitoring_source_runtime"
down_revision: str | None = "0007_monitoring_delivery"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("monitoring_raw_events", sa.Column("source_snapshot", sa.JSON(), nullable=True))
    op.create_table(
        "monitoring_source_runtime",
        sa.Column(
            "source_id",
            sa.String(128),
            sa.ForeignKey("monitoring_sources.source_id"),
            primary_key=True,
        ),
        sa.Column("last_contact_at", sa.DateTime(timezone=True)),
        sa.Column("last_valid_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(64)),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("accepted", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("monitoring_source_runtime")
    op.drop_column("monitoring_raw_events", "source_snapshot")
