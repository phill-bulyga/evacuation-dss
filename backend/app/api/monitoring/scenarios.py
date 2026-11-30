from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from app.api.dependencies import SessionDependency
from app.api.monitoring.auth import require_operator
from app.core.settings import settings
from app.db.monitoring import (
    MonitoringScenario,
    ProcessedEvent,
    ProcessingError,
    RawEvent,
    ScenarioRun,
)
from app.monitoring.scenario_jobs import create_run
from app.monitoring.scenarios import Manifest, RunMode, ScenarioConfig, ScenarioPlan, Truth
from app.monitoring.schemas import Contract
from app.monitoring.spatial import validate_geometry
from app.monitoring.synchronization import utc
from app.monitoring.water_replay import ReplayKind, WaterReplay, build_water_replay

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])
Limit = Annotated[int, Query(ge=1, le=100)]


class ScenarioView(Contract):
    id: str
    config: ScenarioConfig


class RunOptions(Contract):
    mode: RunMode = "accelerated"


class RunView(Contract):
    id: str
    scenario_id: str
    dataset: str
    status: Literal["scheduled", "running", "draining", "completed", "stopped"]
    mode: RunMode
    started_at: datetime
    dispatched: int
    accepted: int
    duplicates: int
    rejected: int
    processed: int
    failed: int
    manifest: Manifest
    config: ScenarioConfig


@router.get("/scenarios/water-replay")
def water_replay(kind: ReplayKind = "rise") -> WaterReplay:
    return build_water_replay(kind)


def retrieve(run_id: str, session: SessionDependency, *, lock: bool = False) -> ScenarioRun:
    run = session.get(ScenarioRun, run_id, with_for_update=lock)
    if run is None:
        raise HTTPException(404, "Scenario run not found")
    return run


def view(run: ScenarioRun, session: SessionDependency) -> RunView:
    count = session.scalar(
        select(func.count())
        .select_from(ProcessedEvent)
        .join(RawEvent, RawEvent.id == ProcessedEvent.raw_id)
        .where(RawEvent.run_id == run.id)
    )
    failed = session.scalar(
        select(func.count())
        .select_from(ProcessingError)
        .join(RawEvent, RawEvent.id == ProcessingError.raw_id)
        .where(RawEvent.run_id == run.id, ProcessingError.terminal)
    )
    return RunView.model_validate(
        {
            "id": run.id,
            "scenario_id": run.scenario_id,
            "dataset": f"run:{run.id}",
            "status": run.status,
            "mode": run.mode,
            "started_at": utc(run.started_at),
            "dispatched": run.cursor,
            "accepted": run.accepted,
            "duplicates": run.duplicates,
            "rejected": run.rejected,
            "processed": count or 0,
            "failed": failed or 0,
            "manifest": run.manifest,
            "config": run.configuration,
        }
    )


@router.get("/scenarios")
def scenarios(session: SessionDependency, limit: Limit = 20) -> list[ScenarioView]:
    rows = session.scalars(select(MonitoringScenario).order_by(MonitoringScenario.id).limit(limit))
    return [
        ScenarioView(id=row.id, config=ScenarioConfig.model_validate(row.config)) for row in rows
    ]


@router.post("/scenarios", status_code=201, dependencies=[Depends(require_operator)])
def create(config: ScenarioConfig, session: SessionDependency) -> ScenarioView:
    if config.zone is not None:
        try:
            validate_geometry(config.zone)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    scenario_id = str(uuid4())
    session.add(MonitoringScenario(id=scenario_id, config=config.model_dump(mode="json")))
    session.commit()
    return ScenarioView(id=scenario_id, config=config)


@router.post(
    "/scenarios/{scenario_id}/runs", status_code=202, dependencies=[Depends(require_operator)]
)
def start(scenario_id: str, options: RunOptions, session: SessionDependency) -> RunView:
    row = session.get(MonitoringScenario, scenario_id)
    if row is None:
        raise HTTPException(404, "Scenario not found")
    run = create_run(session, row, options.mode, datetime.now(UTC), settings.monitoring_fusion)
    result = view(run, session)
    session.commit()
    return result


@router.get("/scenario-runs")
def recent_runs(session: SessionDependency, limit: Limit = 20) -> list[RunView]:
    rows = session.scalars(
        select(ScenarioRun).order_by(ScenarioRun.started_at.desc(), ScenarioRun.id).limit(limit)
    )
    return [view(row, session) for row in rows]


@router.get("/scenario-runs/{run_id}")
def detail(run_id: str, session: SessionDependency) -> RunView:
    return view(retrieve(run_id, session), session)


@router.post("/scenario-runs/{run_id}/stop", dependencies=[Depends(require_operator)])
def stop(run_id: str, session: SessionDependency) -> RunView:
    run = retrieve(run_id, session, lock=True)
    if run.status in {"scheduled", "running", "draining"}:
        run.status = "stopped"
    result = view(run, session)
    session.commit()
    return result


@router.get("/scenario-runs/{run_id}/truth")
def truth(
    run_id: str,
    session: SessionDependency,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Limit = 100,
) -> list[Truth]:
    run = retrieve(run_id, session)
    return [Truth.model_validate(row) for row in run.plan["truth"][offset : offset + limit]]


@router.get("/scenario-runs/{run_id}/plan")
def plan(run_id: str, session: SessionDependency) -> ScenarioPlan:
    return ScenarioPlan.model_validate(retrieve(run_id, session).plan)
