from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.monitoring.filters import in_dataset
from app.core.settings import settings
from app.db.monitoring import ProcessedEvent, RawEvent
from app.monitoring.preprocessing import NormalizedMeasurement
from app.monitoring.state_store import normalized_adapter
from app.monitoring.synchronization import utc
from app.monitoring.water_level import (
    Reading,
    WaterAssessment,
    assess_water_level,
    context_bounds,
    within_range,
)

CONTEXT_LIMIT = 2000


def reading(
    raw_id: int, source_id: str, event_time: datetime, measurements: list[NormalizedMeasurement]
) -> Reading | None:
    for item in measurements:
        if item["parameter"] == "water_level":
            return Reading(raw_id, source_id, utc(event_time), item["value"], not item["flags"])
    return None


def dataset_for(raw: RawEvent) -> str:
    if raw.run_id is not None:
        return f"run:{raw.run_id}"
    declared = (raw.source_snapshot or {}).get("synthetic_dataset")
    if declared is not None:
        return f"synthetic:{declared}"
    if raw.payload.get("metadata", {}).get("synthetic") is True:
        return f"demo-source:{raw.source_id}"
    return "live"


def water_assessment(
    session: Session, raw: RawEvent, measurements: list[NormalizedMeasurement]
) -> WaterAssessment | None:
    target = reading(raw.id, raw.source_id, raw.event_time, measurements)
    if target is None:
        return None
    configured = next(
        (
            (key, station)
            for key, station in settings.monitoring_water_stations.items()
            if raw.source_id in station.sources
        ),
        None,
    )
    if configured is None:
        return None
    station_id, station = configured
    if not within_range(target, station) or target.value_m < station.high_m:
        return assess_water_level(target, station_id, station, [])

    first, last = context_bounds(target.at, station)
    query = (
        select(
            RawEvent.id,
            RawEvent.source_id,
            RawEvent.event_time,
            ProcessedEvent.payload["measurements"].label("measurements"),
        )
        .join(ProcessedEvent, ProcessedEvent.raw_id == RawEvent.id)
        .where(
            RawEvent.source_id.in_(station.sources),
            RawEvent.event_time >= first,
            RawEvent.event_time <= min(last, datetime.now(UTC)),
            RawEvent.import_id == raw.import_id,
            in_dataset(dataset_for(raw), session),
        )
        .order_by(RawEvent.event_time, RawEvent.id)
        .limit(CONTEXT_LIMIT + 1)
    )
    rows = session.execute(query).mappings().all()
    if len(rows) > CONTEXT_LIMIT:
        return assess_water_level(target, station_id, station, [], truncated=True)
    context = [
        sample
        for row in rows
        if (
            sample := reading(
                row["id"],
                row["source_id"],
                row["event_time"],
                normalized_adapter.validate_python(row["measurements"]),
            )
        )
        is not None
    ]
    return assess_water_level(target, station_id, station, context)
