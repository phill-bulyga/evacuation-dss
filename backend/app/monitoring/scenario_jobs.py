from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.monitoring import (
    MonitoringScenario,
    MonitoringSource,
    MonitoringZone,
    ProcessingJob,
    RawEvent,
    ScenarioRun,
)
from app.monitoring.fusion import FusionPolicy
from app.monitoring.ingestion import IngressContext, accept_event
from app.monitoring.scenarios import (
    RunMode,
    ScenarioConfig,
    ScheduledEvent,
    generate,
    manifest,
    payload,
)
from app.monitoring.schemas import SourceCreate, ZoneCreate
from app.monitoring.spatial import validate_geometry
from app.monitoring.synchronization import utc


def create_run(
    session: Session,
    scenario: MonitoringScenario,
    mode: RunMode,
    now: datetime,
    policy: FusionPolicy,
) -> ScenarioRun:
    config = ScenarioConfig.model_validate(scenario.config)
    plan = generate(config)
    validate_geometry(plan.zone)
    run_id = str(uuid4())
    run = ScenarioRun(
        id=run_id,
        scenario_id=scenario.id,
        mode=mode,
        started_at=now,
        next_at=now + timedelta(seconds=plan.events[0].delivery if mode == "realtime" else 0),
        status="scheduled",
        configuration=config.model_dump(mode="json"),
        plan=plan.model_dump(mode="json"),
        manifest=manifest(plan).model_dump(mode="json"),
        fusion_policy=policy.model_dump(mode="json"),
    )
    session.add(run)
    session.flush()
    zone = ZoneCreate(zone_id=f"{run_id}:zone", name=config.kind, geometry=plan.zone)
    session.add(
        MonitoringZone(zone_id=zone.zone_id, definition=zone.model_dump(mode="json"), run_id=run_id)
    )
    for spec in plan.sources:
        source = SourceCreate(
            source_id=f"{run_id}:{spec.key}",
            name=spec.key,
            modality=spec.modality,
            location=spec.location,
            expected_parameters=spec.expected_parameters,
        )
        session.add(
            MonitoringSource(
                source_id=source.source_id, definition=source.model_dump(mode="json"), run_id=run_id
            )
        )
    return run


def mark_completed(session: Session, run: ScenarioRun) -> None:
    if run.status != "draining":
        return
    session.flush()
    outstanding = session.scalar(
        select(ProcessingJob.raw_id)
        .join(RawEvent, RawEvent.id == ProcessingJob.raw_id)
        .where(RawEvent.run_id == run.id)
        .limit(1)
    )
    if outstanding is None:
        run.status = "completed"


def advance(session: Session, now: datetime, *, max_future_seconds: int = 60) -> bool:
    with session.begin():
        run = session.scalar(
            select(ScenarioRun)
            .where(
                ScenarioRun.status.in_(("scheduled", "running")),
                ScenarioRun.next_at <= now,
            )
            .order_by(ScenarioRun.next_at, ScenarioRun.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if run is None:
            return False
        entries = run.plan["events"]
        entry = ScheduledEvent.model_validate(entries[run.cursor])
        config = ScenarioConfig.model_validate(run.configuration)
        context = IngressContext(
            now=now,
            run_id=run.id,
            logical_received_at=utc(config.start) + timedelta(seconds=entry.delivery),
        )
        receipt = accept_event(
            session,
            payload(entry, run.id, config),
            context,
            max_future_seconds=max_future_seconds,
        )
        run.cursor += 1
        if receipt.status == "accepted":
            run.accepted += 1
        elif receipt.status == "duplicate":
            run.duplicates += 1
        else:
            run.rejected += 1
        if run.cursor == len(entries):
            run.status = "draining"
            mark_completed(session, run)
        else:
            run.status = "running"
            if run.mode == "realtime":
                run.next_at = utc(run.started_at) + timedelta(
                    seconds=ScheduledEvent.model_validate(entries[run.cursor]).delivery
                )
            else:
                # Rotate between due runs when more than one accelerated run is active.
                run.next_at = now
    return True
