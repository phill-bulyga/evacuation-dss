from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_monitoring_zone_states"
down_revision: str | None = "0004_monitoring_ingestion"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitoring_zones",
        sa.Column("zone_id", sa.String(128), primary_key=True),
        sa.Column("definition", sa.JSON(), nullable=False),
    )
    op.create_table(
        "monitoring_environment_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "zone_id", sa.String(128), sa.ForeignKey("monitoring_zones.zone_id"), nullable=False
        ),
        sa.Column("dataset", sa.String(160), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.UniqueConstraint(
            "zone_id",
            "dataset",
            "window_start",
            "policy_id",
            "revision",
            name="uq_monitoring_state_revision",
        ),
    )
    op.create_table(
        "monitoring_window_membership",
        sa.Column(
            "zone_id", sa.String(128), sa.ForeignKey("monitoring_zones.zone_id"), primary_key=True
        ),
        sa.Column("dataset", sa.String(160), primary_key=True),
        sa.Column("window_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("policy_id", sa.String(64), primary_key=True),
        sa.Column(
            "raw_id", sa.Integer(), sa.ForeignKey("monitoring_raw_events.id"), primary_key=True
        ),
    )


def downgrade() -> None:
    op.drop_table("monitoring_window_membership")
    op.drop_table("monitoring_environment_states")
    op.drop_table("monitoring_zones")
