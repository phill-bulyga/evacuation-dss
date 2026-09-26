from collections.abc import Sequence

from alembic import op

revision: str = "0002_run_history_index"
down_revision: str | None = "0001_initial"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_decision_runs_created_at", "decision_runs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_decision_runs_created_at", table_name="decision_runs")
