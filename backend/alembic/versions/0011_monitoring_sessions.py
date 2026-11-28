from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_monitoring_sessions"
down_revision: str | None = "0010_monitoring_postgis"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitoring_sessions",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("user", sa.String(128), nullable=False),
        sa.Column("credential_digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_monitoring_sessions_expires_at", "monitoring_sessions", ["expires_at"])


def downgrade() -> None:
    op.drop_table("monitoring_sessions")
