from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_monitoring_scenarios"
down_revision: str | None = "0005_monitoring_zone_states"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monitoring_scenarios",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("config", sa.JSON(), nullable=False),
    )
    op.create_table(
        "monitoring_scenario_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "scenario_id", sa.String(36), sa.ForeignKey("monitoring_scenarios.id"), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("cursor", sa.Integer(), nullable=False),
        sa.Column("accepted", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("fusion_policy", sa.JSON(), nullable=False),
    )
    for field in ("scenario_id", "next_at", "status"):
        op.create_index(f"ix_monitoring_scenario_runs_{field}", "monitoring_scenario_runs", [field])
    op.create_table(
        "monitoring_imports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("format", sa.String(16), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("original", sa.LargeBinary(), nullable=False),
    )
    for table in (
        "monitoring_sources",
        "monitoring_zones",
        "monitoring_raw_events",
        "monitoring_rejected_events",
    ):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("run_id", sa.String(36), nullable=True))
            batch.create_foreign_key(
                f"fk_{table}_run", "monitoring_scenario_runs", ["run_id"], ["id"]
            )
            if table != "monitoring_sources":
                batch.create_index(f"ix_{table}_run_id", ["run_id"])
            if table in {"monitoring_raw_events", "monitoring_rejected_events"}:
                batch.add_column(sa.Column("import_id", sa.Integer(), nullable=True))
                batch.create_foreign_key(
                    f"fk_{table}_import", "monitoring_imports", ["import_id"], ["id"]
                )
                batch.create_index(f"ix_{table}_import_id", ["import_id"])
            if table == "monitoring_raw_events":
                batch.add_column(sa.Column("logical_received_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for table in (
        "monitoring_rejected_events",
        "monitoring_raw_events",
        "monitoring_zones",
        "monitoring_sources",
    ):
        with op.batch_alter_table(table) as batch:
            if table == "monitoring_raw_events":
                batch.drop_column("logical_received_at")
            if table in {"monitoring_raw_events", "monitoring_rejected_events"}:
                batch.drop_index(f"ix_{table}_import_id")
                batch.drop_constraint(f"fk_{table}_import", type_="foreignkey")
                batch.drop_column("import_id")
            if table != "monitoring_sources":
                batch.drop_index(f"ix_{table}_run_id")
            batch.drop_constraint(f"fk_{table}_run", type_="foreignkey")
            batch.drop_column("run_id")
    op.drop_table("monitoring_imports")
    op.drop_table("monitoring_scenario_runs")
    op.drop_table("monitoring_scenarios")
