from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_monitoring_ingestion"
down_revision: str | None = "0003_engine_version"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitoring_sources",
        sa.Column("source_id", sa.String(128), primary_key=True),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "monitoring_raw_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "source_id",
            sa.String(128),
            sa.ForeignKey("monitoring_sources.source_id"),
            nullable=False,
        ),
        sa.Column("event_id", sa.String(128), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("original", sa.LargeBinary(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.UniqueConstraint("source_id", "event_id", name="uq_monitoring_event"),
    )
    op.create_index("ix_monitoring_raw_events_source_id", "monitoring_raw_events", ["source_id"])
    op.create_index("ix_monitoring_raw_events_event_time", "monitoring_raw_events", ["event_time"])
    op.create_table(
        "monitoring_rejected_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("original", sa.LargeBinary(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
    )
    op.create_table(
        "monitoring_outbox",
        sa.Column(
            "raw_id", sa.Integer(), sa.ForeignKey("monitoring_raw_events.id"), primary_key=True
        ),
    )
    op.create_table(
        "monitoring_processed_events",
        sa.Column(
            "raw_id", sa.Integer(), sa.ForeignKey("monitoring_raw_events.id"), primary_key=True
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("method_version", sa.String(32), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("monitoring_processed_events")
    op.drop_table("monitoring_outbox")
    op.drop_table("monitoring_rejected_events")
    op.drop_table("monitoring_raw_events")
    op.drop_table("monitoring_sources")
