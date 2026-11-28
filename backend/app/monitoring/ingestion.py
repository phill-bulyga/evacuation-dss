import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Never

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.monitoring import MonitoringSource, ProcessingJob, RawEvent, RejectedEvent
from app.monitoring.schemas import Contract, SourceCreate, parse_event
from app.monitoring.spatial import validate_geometry
from app.monitoring.validation import validate_units


class Receipt(Contract):
    raw_id: int | None = None
    rejection_id: int | None = None
    status: Literal["accepted", "duplicate", "conflict", "rejected"]
    reason: str | None = None


@dataclass(frozen=True)
class IngressContext:
    now: datetime
    run_id: str | None = None
    logical_received_at: datetime | None = None
    import_id: int | None = None
    expected_source: SourceCreate | None = None


def reject(
    session: Session,
    original: bytes,
    context: IngressContext,
    reason: str,
    *,
    conflict: bool = False,
) -> Receipt:
    row = RejectedEvent(
        original=original,
        received_at=context.now,
        reason=reason,
        run_id=context.run_id,
        import_id=context.import_id,
    )
    session.add(row)
    session.flush()
    return Receipt(
        rejection_id=row.id, status="conflict" if conflict else "rejected", reason=reason
    )


def invalid_constant(value: str) -> Never:
    raise ValueError(f"Invalid JSON number: {value}")


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def contains_nul(value: object) -> bool:
    if isinstance(value, str):
        return "\x00" in value
    if isinstance(value, dict):
        return any(contains_nul(key) or contains_nul(item) for key, item in value.items())
    if isinstance(value, list):
        return any(contains_nul(item) for item in value)
    return False


def ingest(session: Session, original: bytes, *, max_future_seconds: int) -> Receipt:
    with session.begin():
        return accept_event(
            session,
            original,
            IngressContext(now=datetime.now(UTC)),
            max_future_seconds=max_future_seconds,
        )


def accept_event(
    session: Session, original: bytes, context: IngressContext, *, max_future_seconds: int
) -> Receipt:
    try:
        body = json.loads(
            original.decode("utf-8"), parse_constant=invalid_constant, object_pairs_hook=unique_keys
        )
        canonical = json.dumps(
            body, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False
        ).encode("utf-8")
        if contains_nul(body):
            raise ValueError("JSON must not contain NUL characters")
        event = parse_event(body)
        validate_units(event)
        if event.location is not None:
            validate_geometry(event.location)
    except ValidationError as exc:
        return reject(
            session, original, context, exc.json(include_input=False, include_context=False)
        )
    except (ValueError, RecursionError):
        return reject(session, original, context, "Invalid JSON, geometry, parameter or unit")
    digest = hashlib.sha256(canonical).hexdigest()
    matching = select(RawEvent).where(
        RawEvent.source_id == event.source_id, RawEvent.event_id == event.event_id
    )

    def existing(row: RawEvent) -> Receipt:
        if row.digest == digest:
            return Receipt(raw_id=row.id, status="duplicate")
        return reject(session, original, context, "Event ID has different content", conflict=True)

    if context.expected_source is not None and event.source_id != context.expected_source.source_id:
        return reject(session, original, context, "Event source does not match its connector")
    source = session.get(MonitoringSource, event.source_id)
    if source is None or source.run_id != context.run_id:
        return reject(session, original, context, "Source is unknown for this ingestion scope")
    definition = SourceCreate.model_validate(source.definition)
    if (definition.connection_config is not None or context.expected_source is not None) and (
        context.expected_source != definition
    ):
        return reject(session, original, context, "Event requires its configured connector")
    duplicate = session.scalar(matching)
    if duplicate is not None:
        return existing(duplicate)
    if not source.active:
        return reject(session, original, context, "Source is inactive")
    if definition.modality != event.modality:
        return reject(session, original, context, "Event modality does not match the source")
    clock = context.logical_received_at or context.now
    if event.event_time > clock + timedelta(seconds=max_future_seconds):
        return reject(session, original, context, "Event time exceeds the future-time allowance")
    dialect = session.get_bind().dialect.name
    insert = sqlite_insert if dialect == "sqlite" else pg_insert
    statement = (
        insert(RawEvent)
        .values(
            source_id=event.source_id,
            event_id=event.event_id,
            received_at=context.now,
            event_time=event.event_time,
            original=original,
            digest=digest,
            payload=event.model_dump(mode="json"),
            source_snapshot=definition.model_dump(mode="json"),
            run_id=context.run_id,
            import_id=context.import_id,
            logical_received_at=context.logical_received_at,
        )
        .on_conflict_do_nothing(index_elements=["source_id", "event_id"])
        .returning(RawEvent.id)
    )
    raw_id = session.scalar(statement)
    if raw_id is None:
        return existing(session.scalars(matching).one())
    session.add(ProcessingJob(raw_id=raw_id))
    return Receipt(raw_id=raw_id, status="accepted")
