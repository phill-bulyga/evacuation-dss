from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import SessionDependency
from app.api.monitoring.auth import require_admin
from app.db.monitoring import EnvironmentState, MonitoringZone, ScenarioRun
from app.monitoring.scenarios import ScenarioConfig, ScheduledEvent
from app.monitoring.schemas import Contract, Identifier, ZoneCreate
from app.monitoring.spatial import validate_geometry
from app.monitoring.state_store import StateSnapshot
from app.monitoring.synchronization import utc, window_closed

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])

Limit = Annotated[int, Query(ge=1, le=100)]


class StateView(Contract):
    id: int
    zone_id: str
    dataset: str
    window_start: datetime
    window_end: datetime
    policy_id: str
    revision: int
    closed: bool
    snapshot: StateSnapshot


class Provenance(Contract):
    state_id: int
    events: list[int]
    parameters: dict[str, list[int]]


def view(row: EnvironmentState, at: datetime, run: ScenarioRun | None = None) -> StateView:
    snapshot = StateSnapshot.model_validate(row.payload)
    end = utc(row.window_end)
    finalized = False
    if run is not None and run.cursor:
        last = ScheduledEvent.model_validate(run.plan["events"][run.cursor - 1])
        config = ScenarioConfig.model_validate(run.configuration)
        at = utc(config.start) + timedelta(seconds=last.delivery)
        finalized = run.status == "completed"
    return StateView(
        id=row.id,
        zone_id=row.zone_id,
        dataset=row.dataset,
        window_start=utc(row.window_start),
        window_end=end,
        policy_id=row.policy_id,
        revision=row.revision,
        closed=finalized or window_closed(end, at, snapshot.config.window),
        snapshot=snapshot,
    )


def render_states(
    session: SessionDependency, rows: Iterable[EnvironmentState], at: datetime
) -> list[StateView]:
    runs: dict[str, ScenarioRun | None] = {}
    result = []
    for row in rows:
        run = None
        if row.dataset.startswith("run:"):
            run_id = row.dataset.removeprefix("run:")
            if run_id not in runs:
                runs[run_id] = session.get(ScenarioRun, run_id)
            run = runs[run_id]
        result.append(view(row, at, run))
    return result


@router.post("/zones", status_code=201, dependencies=[Depends(require_admin)])
def create_zone(zone: ZoneCreate, session: SessionDependency) -> ZoneCreate:
    try:
        validate_geometry(zone.geometry)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    session.add(MonitoringZone(zone_id=zone.zone_id, definition=zone.model_dump(mode="json")))
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if session.get(MonitoringZone, zone.zone_id) is None:
            raise
        raise HTTPException(409, "Zone already exists") from exc
    return zone


@router.get("/zones")
def zones(
    session: SessionDependency,
    limit: Limit = 100,
    after: Identifier | None = None,
    dataset: Annotated[str | None, Query(max_length=160)] = None,
) -> list[ZoneCreate]:
    query = select(MonitoringZone).order_by(MonitoringZone.zone_id).limit(limit)
    if dataset is not None:
        run_id = dataset.removeprefix("run:") if dataset.startswith("run:") else None
        query = query.where(MonitoringZone.run_id == run_id)
    if after is not None:
        query = query.where(MonitoringZone.zone_id > after)
    return [ZoneCreate.model_validate(row.definition) for row in session.scalars(query)]


@router.get("/states")
def states(
    session: SessionDependency,
    zone_id: Identifier | None = None,
    dataset: Annotated[str | None, Query(max_length=160)] = None,
    before: Annotated[int | None, Query(gt=0)] = None,
    limit: Limit = 20,
) -> list[StateView]:
    model = EnvironmentState
    query = select(model).order_by(model.id.desc()).limit(limit)
    if zone_id is not None:
        query = query.where(model.zone_id == zone_id)
    if dataset is not None:
        query = query.where(model.dataset == dataset)
    if before is not None:
        query = query.where(model.id < before)
    now = datetime.now(UTC)
    return render_states(session, session.scalars(query), now)


@router.get("/states/latest")
def latest(
    session: SessionDependency,
    dataset: Annotated[str, Query(min_length=1, max_length=160)] = "live",
    zone_id: Identifier | None = None,
    limit: Limit = 20,
) -> list[StateView]:
    model = EnvironmentState
    rank = func.row_number().over(
        partition_by=model.zone_id, order_by=(model.window_end.desc(), model.id.desc())
    )
    query = select(model.id, rank.label("rank")).where(model.dataset == dataset)
    if zone_id is not None:
        query = query.where(model.zone_id == zone_id)
    ranked = query.subquery()
    rows = session.scalars(
        select(model)
        .join(ranked, ranked.c.id == model.id)
        .where(ranked.c.rank == 1)
        .order_by(model.zone_id)
        .limit(limit)
    )
    now = datetime.now(UTC)
    return render_states(session, rows, now)


@router.get("/states/series")
def series(
    session: SessionDependency,
    zone_id: Identifier,
    dataset: Annotated[str, Query(max_length=160)] = "live",
    limit: Limit = 30,
) -> list[StateView]:
    model = EnvironmentState
    rank = func.row_number().over(partition_by=model.window_start, order_by=model.id.desc())
    ranked = (
        select(model.id, rank.label("rank"))
        .where(model.zone_id == zone_id, model.dataset == dataset)
        .subquery()
    )
    rows = session.scalars(
        select(model)
        .join(ranked, ranked.c.id == model.id)
        .where(ranked.c.rank == 1)
        .order_by(model.window_start.desc())
        .limit(limit)
    )
    return render_states(session, rows, datetime.now(UTC))


@router.get("/states/{state_id}/provenance")
def provenance(state_id: int, session: SessionDependency) -> Provenance:
    row = session.get(EnvironmentState, state_id)
    if row is None:
        raise HTTPException(404, "State revision not found")
    content = StateSnapshot.model_validate(row.payload).content
    return Provenance(
        state_id=row.id,
        events=[item.raw_id for item in content.events],
        parameters={key: parameter.raw_ids for key, parameter in content.parameters.items()},
    )
