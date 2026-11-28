from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, FiniteFloat, StringConstraints, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import SessionDependency
from app.api.monitoring.auth import require_admin
from app.core.settings import settings
from app.db.monitoring import MonitoringSource, RawEvent, ScenarioRun, SourceRuntime
from app.monitoring.connections import NetworkEndpoint, RESTEndpoint
from app.monitoring.schemas import ConnectionReference, Contract, Identifier, Point, SourceCreate
from app.monitoring.source_runtime import SourceStatus
from app.monitoring.synchronization import utc
from app.monitoring.validation import PARAMETERS

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class SourcePatch(Contract):
    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
        | None
    ) = None
    location: Point | None = None
    sampling_interval: Annotated[FiniteFloat, Field(gt=0)] | None = None
    reliability: Annotated[FiniteFloat, Field(ge=0, le=1)] | None = None
    expected_parameters: tuple[Identifier, ...] | None = None
    synthetic_dataset: Identifier | None = None
    connection_config: ConnectionReference | None = None


class SourceView(Contract):
    source: SourceCreate
    active: bool
    source_type: Literal["manual", "synthetic", "rest", "mqtt"]
    status: SourceStatus
    last_event_at: datetime | None = None
    last_contact_at: datetime | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    event_count: int = 0
    duplicate_count: int = 0
    rejected_count: int = 0


def endpoint_for(source: SourceCreate) -> NetworkEndpoint | None:
    reference = source.connection_config
    if reference is None:
        return None
    endpoint = settings.monitoring_connectors.get(reference.connector_id)
    if (
        endpoint is None
        or endpoint.type != reference.type
        or endpoint.source_id != source.source_id
    ):
        return None
    return endpoint


def configured(source: SourceCreate) -> SourceCreate:
    if extra := set(source.expected_parameters) - PARAMETERS.keys():
        raise HTTPException(422, f"Unknown expected parameters: {sorted(extra)}")
    if source.connection_config is None:
        return source
    endpoint = endpoint_for(source)
    if endpoint is None:
        raise HTTPException(422, "Connector is not approved for this source and transport")
    if endpoint.data_class == "test":
        return source.model_copy(
            update={"synthetic_dataset": source.connection_config.connector_id}
        )
    return source


def status_for(
    row: MonitoringSource,
    source: SourceCreate,
    runtime: SourceRuntime | None,
    last_event: datetime | None,
    now: datetime,
) -> SourceStatus:
    if not row.active:
        return "inactive"
    if source.connection_config is not None:
        endpoint = endpoint_for(source)
        if endpoint is None or (
            endpoint.data_class == "test"
            and source.synthetic_dataset != source.connection_config.connector_id
        ):
            return "unavailable"
        if runtime is None:
            return "degraded"
        if runtime.consecutive_failures >= 3:
            return "unavailable"
        transport_ttl = (
            3 * endpoint.poll_seconds + endpoint.timeout_seconds
            if isinstance(endpoint, RESTEndpoint)
            else 35 + endpoint.timeout_seconds
        )
        contact = runtime.last_contact_at
        if contact is None:
            return "degraded"
        if (now - utc(contact)).total_seconds() > max(15, transport_ttl):
            return "unavailable"
        if runtime.consecutive_failures or runtime.last_error:
            return "degraded"
    if source.sampling_interval is not None and (
        last_event is None or (now - utc(last_event)).total_seconds() > 3 * source.sampling_interval
    ):
        return "degraded"
    return "active"


def source_views(session: SessionDependency, rows: list[MonitoringSource]) -> list[SourceView]:
    ids = [row.source_id for row in rows]
    if not ids:
        return []
    stats = {
        key: (count, last)
        for key, count, last in session.execute(
            select(RawEvent.source_id, func.count(), func.max(RawEvent.received_at))
            .where(RawEvent.source_id.in_(ids))
            .group_by(RawEvent.source_id)
        )
    }
    runtimes = {
        item.source_id: item
        for item in session.scalars(select(SourceRuntime).where(SourceRuntime.source_id.in_(ids)))
    }
    run_ids = {row.run_id for row in rows if row.run_id is not None}
    finished = (
        set(
            session.scalars(
                select(ScenarioRun.id).where(
                    ScenarioRun.id.in_(run_ids),
                    ScenarioRun.status.in_(("completed", "stopped")),
                )
            )
        )
        if run_ids
        else set()
    )
    now = datetime.now(UTC)
    result = []
    for row in rows:
        source = SourceCreate.model_validate(row.definition)
        runtime = runtimes.get(row.source_id)
        count, last = stats.get(row.source_id, (0, None))
        result.append(
            SourceView(
                source=source,
                active=row.active,
                source_type=(
                    "synthetic"
                    if row.run_id is not None
                    else source.connection_config.type
                    if source.connection_config is not None
                    else "manual"
                ),
                status="inactive"
                if row.run_id in finished
                else status_for(row, source, runtime, last, now),
                last_event_at=utc(last) if last is not None else None,
                last_contact_at=utc(runtime.last_contact_at)
                if runtime and runtime.last_contact_at is not None
                else None,
                last_error=runtime.last_error if runtime else None,
                consecutive_failures=runtime.consecutive_failures if runtime else 0,
                event_count=count,
                duplicate_count=runtime.duplicates if runtime else 0,
                rejected_count=runtime.rejected if runtime else 0,
            )
        )
    return result


@router.get("/sources")
def sources(
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    after: Identifier | None = None,
) -> list[SourceView]:
    query = select(MonitoringSource).order_by(MonitoringSource.source_id).limit(limit)
    if after is not None:
        query = query.where(MonitoringSource.source_id > after)
    return source_views(session, list(session.scalars(query)))


@router.post("/sources", status_code=201, dependencies=[Depends(require_admin)])
def register_source(source: SourceCreate, session: SessionDependency) -> SourceView:
    source = configured(source)
    row = MonitoringSource(source_id=source.source_id, definition=source.model_dump(mode="json"))
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if session.get(MonitoringSource, source.source_id) is None:
            raise
        raise HTTPException(409, "Source ID already exists") from exc
    return source_views(session, [row])[0]


def retrieve(source_id: str, session: SessionDependency, *, lock: bool = False) -> MonitoringSource:
    row = session.get(MonitoringSource, source_id, with_for_update=lock)
    if row is None:
        raise HTTPException(404, "Source not found")
    if lock and row.run_id is not None:
        raise HTTPException(409, "Source is managed by a scenario run")
    return row


@router.get("/sources/{source_id}")
def detail(source_id: str, session: SessionDependency) -> SourceView:
    return source_views(session, [retrieve(source_id, session)])[0]


@router.patch("/sources/{source_id}", dependencies=[Depends(require_admin)])
def patch(source_id: str, changes: SourcePatch, session: SessionDependency) -> SourceView:
    row = retrieve(source_id, session, lock=True)
    old = SourceCreate.model_validate(row.definition)
    try:
        source = configured(
            SourceCreate.model_validate(
                {
                    **row.definition,
                    **changes.model_dump(exclude_unset=True, mode="json"),
                }
            )
        )
    except ValidationError as exc:
        raise HTTPException(422, "Invalid source configuration") from exc
    if old.connection_config != source.connection_config:
        runtime = session.get(SourceRuntime, source_id)
        if runtime is not None:
            session.delete(runtime)
    row.definition = source.model_dump(mode="json")
    session.commit()
    return source_views(session, [row])[0]


def set_active(source_id: str, active: bool, session: SessionDependency) -> SourceView:
    row = retrieve(source_id, session, lock=True)
    row.active = active
    session.commit()
    return source_views(session, [row])[0]


@router.post("/sources/{source_id}/activate", dependencies=[Depends(require_admin)])
def activate(source_id: str, session: SessionDependency) -> SourceView:
    return set_active(source_id, True, session)


@router.post("/sources/{source_id}/deactivate", dependencies=[Depends(require_admin)])
def deactivate(source_id: str, session: SessionDependency) -> SourceView:
    return set_active(source_id, False, session)
