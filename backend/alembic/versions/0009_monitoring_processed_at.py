from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_monitoring_processed_at"
down_revision: str | None = "0008_monitoring_source_runtime"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "monitoring_processed_events",
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("monitoring_processed_events", "processed_at")
