import hashlib
import json
from datetime import datetime

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.monitoring import EnvironmentState, ProcessedEvent, WindowMembership
from app.db.spatial import intersecting_zone_ids
from app.monitoring.fusion import (
    METHOD_VERSION,
    FusionPolicy,
    Observation,
    StateContent,
    build_state,
)
from app.monitoring.preprocessing import NormalizedMeasurement
from app.monitoring.schemas import Contract, SourceCreate, parse_event
from app.monitoring.synchronization import window_closed, window_end, window_starts

normalized_adapter: TypeAdapter[list[NormalizedMeasurement]] = TypeAdapter(
    list[NormalizedMeasurement]
)


class WindowResult(Contract):
    zone_id: str
    window_start: datetime
    state_revision: int | None


class StateSnapshot(Contract):
    config: FusionPolicy
    method_version: str = METHOD_VERSION
    content: StateContent


def observation(row: ProcessedEvent) -> Observation:
    return Observation(
        raw_id=row.raw_id,
        event=parse_event(row.payload["event"]),
        reliability=float(row.payload["source_reliability"]),
        measurements=normalized_adapter.validate_python(row.payload["measurements"]),
        completeness=row.payload.get("completeness"),
        expected_parameters=tuple(row.payload.get("expected_parameters", [])),
    )


def scope_for(item: Observation, source: SourceCreate) -> str:
    if source.synthetic_dataset is not None:
        return f"synthetic:{source.synthetic_dataset}"
    if item.event.metadata.get("synthetic") is True:
        return f"demo-source:{source.source_id}"
    return "live"


def revise(
    session: Session,
    zone_id: str,
    dataset: str,
    start: datetime,
    end: datetime,
    policy_id: str,
    policy: FusionPolicy,
    item: Observation,
) -> int:
    membership = {
        "zone_id": zone_id,
        "dataset": dataset,
        "window_start": start,
        "policy_id": policy_id,
    }
    previous = session.scalars(
        select(EnvironmentState)
        .filter_by(**membership)
        .order_by(EnvironmentState.revision.desc())
        .limit(1)
    ).first()
    other = session.scalars(
        select(ProcessedEvent)
        .join(WindowMembership, WindowMembership.raw_id == ProcessedEvent.raw_id)
        .where(
            WindowMembership.zone_id == zone_id,
            WindowMembership.dataset == dataset,
            WindowMembership.window_start == start,
            WindowMembership.policy_id == policy_id,
        )
    )
    snapshot = StateSnapshot(
        config=policy,
        content=build_state([*(observation(row) for row in other), item], end, policy),
    )
    revision = 1 if previous is None else previous.revision + 1
    session.add(WindowMembership(**membership, raw_id=item.raw_id))
    session.add(
        EnvironmentState(
            **membership,
            window_end=end,
            revision=revision,
            payload=snapshot.model_dump(mode="json"),
        )
    )
    return revision


def update_states(
    session: Session,
    item: Observation,
    source: SourceCreate,
    received_at: datetime,
    policy: FusionPolicy,
    *,
    run_id: str | None = None,
) -> list[WindowResult]:
    location = item.event.location
    if location is None:
        return []
    dataset = f"run:{run_id}" if run_id is not None else scope_for(item, source)
    config = json.dumps(policy.model_dump(mode="json"), sort_keys=True)
    policy_id = hashlib.sha256(f"{METHOD_VERSION}:{config}".encode()).hexdigest()
    windows = window_starts(item.event.event_time, policy.window)
    results: list[WindowResult] = []
    for zone_id in intersecting_zone_ids(session, location, run_id):
        for start in windows:
            end = window_end(start, policy.window)
            revision = None
            if not window_closed(end, received_at, policy.window):
                revision = revise(session, zone_id, dataset, start, end, policy_id, policy, item)
            results.append(
                WindowResult(zone_id=zone_id, window_start=start, state_revision=revision)
            )
    return results
