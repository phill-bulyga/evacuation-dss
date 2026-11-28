from collections.abc import Sequence

from alembic import op

revision: str = "0010_monitoring_postgis"
down_revision: str | None = "0009_monitoring_processed_at"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute("""
        ALTER TABLE monitoring_zones
        ADD COLUMN geometry_wgs84 geometry(Polygon, 4326)
        GENERATED ALWAYS AS (
            ST_SetSRID(ST_GeomFromGeoJSON(definition ->> 'geometry'), 4326)
        ) STORED
    """)
    op.execute("""
        ALTER TABLE monitoring_processed_events
        ADD COLUMN geography_wgs84 geography(Geometry, 4326)
        GENERATED ALWAYS AS (
            CAST(ST_SetSRID(ST_GeomFromGeoJSON(payload -> 'event' ->> 'location'), 4326)
                AS geography)
        ) STORED
    """)
    op.execute("""
        CREATE INDEX ix_monitoring_zones_geometry_wgs84
        ON monitoring_zones USING GIST (geometry_wgs84)
    """)
    op.execute("""
        CREATE INDEX ix_monitoring_processed_geography_wgs84
        ON monitoring_processed_events USING GIST (geography_wgs84)
        WHERE geography_wgs84 IS NOT NULL
    """)


def downgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE monitoring_processed_events DROP COLUMN geography_wgs84")
    op.execute("ALTER TABLE monitoring_zones DROP COLUMN geometry_wgs84")
