from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session
from sqlalchemy.types import UserDefinedType

from app.db.monitoring import MonitoringZone
from app.monitoring.schemas import Geometry, ZoneCreate
from app.monitoring.spatial import geometry_shape


def intersecting_zone_ids(session: Session, location: Geometry, run_id: str | None) -> list[str]:
    scope = MonitoringZone.run_id == run_id
    if session.get_bind().dialect.name == "postgresql":
        shape = func.ST_SetSRID(func.ST_GeomFromGeoJSON(location.model_dump_json()), 4326)
        return list(
            session.scalars(
                select(MonitoringZone.zone_id)
                .where(scope, func.ST_Intersects(literal_column("geometry_wgs84"), shape))
                .order_by(MonitoringZone.zone_id)
            )
        )

    shape_local = geometry_shape(location)
    zones = session.scalars(select(MonitoringZone).where(scope).order_by(MonitoringZone.zone_id))
    return [
        row.zone_id
        for row in zones
        if geometry_shape(ZoneCreate.model_validate(row.definition).geometry).intersects(
            shape_local
        )
    ]


class Geography(UserDefinedType[str]):
    cache_ok = True

    def get_col_spec(self, **kw: object) -> str:
        return "geography"
