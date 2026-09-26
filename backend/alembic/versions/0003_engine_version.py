from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_engine_version"
down_revision: str | None = "0002_run_history_index"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "decision_runs",
        sa.Column("engine_version", sa.String(32), nullable=False, server_default="legacy"),
    )


def downgrade() -> None:
    op.drop_column("decision_runs", "engine_version")
