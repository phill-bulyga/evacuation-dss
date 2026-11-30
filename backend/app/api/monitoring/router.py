from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import AwareDatetime
from sqlalchemy import ColumnElement, Float, cast, func, literal_column, or_, select, type_coerce
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import SessionDependency
from app.api.monitoring.auth import require_operator
from app.api.monitoring.filters import in_dataset
from app.api.monitoring.water_level import water_assessment
from app.core.settings import settings
from app.db.monitoring import ProcessedEvent, RawEvent
from app.db.spatial import Geography
from app.monitoring.ingestion import Receipt, ingest
from app.monitoring.preprocessing import NormalizedMeasurement
from app.monitoring.schemas import (
    Contract,
    Geometry,
    Identifier,
    Modality,
    MonitoringEvent,
    parse_event,
)
from app.monitoring.state_store import WindowResult, normalized_adapter
from app.monitoring.synchronization import utc
from app.monitoring.water_level import WaterAssessment

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class EventView(Contract):
    raw_id: int
    event: MonitoringEvent
    received_at: datetime
    run_id: str | None = None
    logical_received_at: datetime | None = None
    import_id: int | None = None
    synthetic: bool = False
    processed_at: datetime | None = None
    processed: bool


@router.post(
    "/events",
    status_code=202,
    responses={200: {}, 409: {}, 413: {}, 422: {}},
    dependencies=[Depends(require_operator)],
)
async def receive(request: Request, response: Response, session: SessionDependency) -> Receipt:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > settings.monitoring_max_event_bytes:
            raise HTTPException(413, "Event exceeds the configured size limit")
        data.extend(chunk)
    receipt = await run_in_threadpool(
        ingest, session, bytes(data), max_future_seconds=settings.monitoring_max_future_seconds
    )
    response.status_code = {"accepted": 202, "duplicate": 200, "conflict": 409, "rejected": 422}[
        receipt.status
    ]
    return receipt


@router.get("/events")
def events(
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: Annotated[int | None, Query(ge=1)] = None,
    run_id: Annotated[str | None, Query(max_length=36)] = None,
    import_id: Annotated[int | None, Query(ge=1)] = None,
    dataset: Annotated[str | None, Query(max_length=160)] = None,
    source_id: Identifier | None = None,
    modality: Modality | None = None,
    q: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
) -> list[EventView]:
    query = (
        select(RawEvent, ProcessedEvent)
        .outerjoin(ProcessedEvent, RawEvent.id == ProcessedEvent.raw_id)
        .order_by(RawEvent.id.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(RawEvent.id < before)
    if run_id is not None:
        query = query.where(RawEvent.run_id == run_id)
    if import_id is not None:
        query = query.where(RawEvent.import_id == import_id)
    if dataset is not None:
        query = query.where(in_dataset(dataset, session))
    if source_id is not None:
        query = query.where(RawEvent.source_id == source_id)
    if modality is not None:
        query = query.where(RawEvent.payload["modality"].as_string() == modality)
    if q is not None:
        query = query.where(
            or_(
                RawEvent.source_id.icontains(q, autoescape=True),
                RawEvent.event_id.icontains(q, autoescape=True),
                RawEvent.payload["message"].as_string().icontains(q, autoescape=True),
            )
        )
    return [event_view(raw, processed) for raw, processed in session.execute(query)]


def event_view(raw: RawEvent, processed: ProcessedEvent | None) -> EventView:
    return EventView(
        raw_id=raw.id,
        event=parse_event(raw.payload),
        received_at=utc(raw.received_at),
        run_id=raw.run_id,
        import_id=raw.import_id,
        logical_received_at=utc(raw.logical_received_at) if raw.logical_received_at else None,
        synthetic=bool(
            raw.run_id
            or (raw.source_snapshot or {}).get("synthetic_dataset")
            or raw.payload.get("metadata", {}).get("synthetic") is True
        ),
        processed_at=utc(processed.processed_at) if processed and processed.processed_at else None,
        processed=processed is not None,
    )


class NearbyObservation(Contract):
    raw_id: int
    source_id: str
    event_id: str
    event_time: datetime
    modality: Modality
    distance_m: float
    location: Geometry


@router.get("/events/nearby")
def nearby(
    session: SessionDependency,
    longitude: Annotated[float, Query(ge=-180, le=180)],
    latitude: Annotated[float, Query(ge=-90, le=90)],
    radius_m: Annotated[float, Query(gt=0, le=200_000)] = 2_500,
    dataset: Annotated[str, Query(min_length=1, max_length=160)] = "live",
    from_time: AwareDatetime | None = None,
    until_time: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[NearbyObservation]:
    if from_time is not None and until_time is not None and from_time >= until_time:
        raise HTTPException(422, "from_time must precede until_time")
    if session.get_bind().dialect.name != "postgresql":
        raise HTTPException(501, "Metric proximity search requires PostgreSQL with PostGIS")
    anchor = cast(func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326), Geography())
    geography = literal_column("monitoring_processed_events.geography_wgs84", type_=Geography())
    distance: ColumnElement[float] = type_coerce(
        func.ST_Distance(geography, anchor, True), Float()
    ).label("distance_m")
    query = (
        select(RawEvent.id.label("raw_id"), ProcessedEvent.payload, distance)
        .join(ProcessedEvent, ProcessedEvent.raw_id == RawEvent.id)
        .where(
            geography.is_not(None),
            in_dataset(dataset, session),
            func.ST_DWithin(geography, anchor, radius_m, True),
        )
        .order_by(distance, RawEvent.id)
        .limit(limit)
    )
    if from_time is not None:
        query = query.where(RawEvent.event_time >= from_time)
    if until_time is not None:
        query = query.where(RawEvent.event_time < until_time)
    result = []
    for row in session.execute(query).mappings():
        event = parse_event(row["payload"]["event"])
        assert event.location is not None
        result.append(
            NearbyObservation(
                raw_id=row["raw_id"],
                source_id=event.source_id,
                event_id=event.event_id,
                event_time=event.event_time,
                modality=event.modality,
                distance_m=float(row["distance_m"]),
                location=event.location,
            )
        )
    return result


@router.get("/events/{raw_id}")
def event_detail(raw_id: int, session: SessionDependency) -> EventView:
    row = session.get(RawEvent, raw_id)
    if row is None:
        raise HTTPException(404, "Event not found")
    return event_view(row, session.get(ProcessedEvent, raw_id))


class ProcessedView(Contract):
    raw_id: int
    method_version: str
    measurements: list[NormalizedMeasurement]
    windows: list[WindowResult]
    water_assessment: WaterAssessment | None = None


@router.get("/events/{raw_id}/processed")
def processed(raw_id: int, session: SessionDependency) -> ProcessedView:
    entry = session.execute(
        select(ProcessedEvent, RawEvent)
        .join(RawEvent, RawEvent.id == ProcessedEvent.raw_id)
        .where(ProcessedEvent.raw_id == raw_id)
    ).one_or_none()
    if entry is None:
        raise HTTPException(404, "Processed event not found")
    row, raw = entry
    measurements = normalized_adapter.validate_python(row.payload["measurements"])
    return ProcessedView(
        raw_id=row.raw_id,
        method_version=row.method_version,
        measurements=measurements,
        windows=[WindowResult.model_validate(item) for item in row.payload.get("windows", [])],
        water_assessment=water_assessment(session, raw, measurements),
    )
