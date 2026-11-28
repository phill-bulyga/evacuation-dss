from typing import Any

from shapely.geometry import shape  # type: ignore[import-untyped]

from app.monitoring.schemas import Geometry, LineString, Point, Position


def crosses_antimeridian(geometry: Geometry) -> bool:
    if isinstance(geometry, Point):
        return False
    paths: list[list[Position]] = (
        [geometry.coordinates] if isinstance(geometry, LineString) else geometry.coordinates
    )
    return any(
        abs(left[0] - right[0]) > 180
        for path in paths
        for left, right in zip(path, path[1:], strict=False)
    )


def geometry_shape(geometry: Geometry) -> Any:
    if crosses_antimeridian(geometry):
        raise ValueError("Split geometries at the antimeridian before ingestion")
    result = shape(geometry.model_dump(mode="json"))
    if result.is_empty or not result.is_valid:
        raise ValueError("Invalid geometry topology")
    return result


def validate_geometry(geometry: Geometry) -> Geometry:
    geometry_shape(geometry)
    return geometry
