from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated

from pydantic import Field
from sqlalchemy import ColumnElement, or_, select, text
from sqlalchemy.orm import Session

from app.db.monitoring import ProcessingError, ProcessingJob, RawEvent, ScenarioRun
from app.monitoring.scenario_jobs import mark_completed
from app.monitoring.schemas import Contract
from app.monitoring.synchronization import utc

# One lock per database serializes state revisions for jobs that share zones and windows.
PROCESSING_LOCK = 629814227


class DeliveryPolicy(Contract):
    batch_size: Annotated[int, Field(ge=1, le=256)] = 16
    stream_capacity: Annotated[int, Field(ge=1, le=100_000)] = 1024
    republish_seconds: Annotated[float, Field(gt=0, le=86400)] = 30
    reclaim_idle_ms: Annotated[int, Field(ge=1, le=3_600_000)] = 5000
    max_attempts: Annotated[int, Field(ge=1, le=20)] = 4
    retry_seconds: Annotated[float, Field(gt=0, le=86400)] = 2


def lock_processing(session: Session) -> None:
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": PROCESSING_LOCK})


def job_due(now: datetime) -> ColumnElement[bool]:
    return or_(ProcessingJob.next_attempt_at.is_(None), ProcessingJob.next_attempt_at <= now)


def relay(
    session: Session,
    now: datetime,
    policy: DeliveryPolicy,
    send: Callable[[int], None],
    capacity: int,
) -> int:
    limit = min(policy.batch_size, capacity)
    if limit <= 0:
        return 0
    with session.begin():
        # Lock before XADD. If the worker dies after XADD, rollback keeps the job eligible.
        jobs = list(
            session.scalars(
                select(ProcessingJob)
                .where(
                    job_due(now),
                    or_(
                        ProcessingJob.published_until.is_(None),
                        ProcessingJob.published_until <= now,
                    ),
                )
                .order_by(ProcessingJob.raw_id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for job in jobs:
            send(job.raw_id)
            job.published_until = now + timedelta(seconds=policy.republish_seconds)
    return len(jobs)


def failed(
    session: Session,
    raw_id: int,
    error: ValueError | TypeError | KeyError | OverflowError,
    now: datetime,
    policy: DeliveryPolicy,
) -> None:
    with session.begin():
        lock_processing(session)
        job = session.get(ProcessingJob, raw_id, with_for_update=True)
        if job is None or (job.next_attempt_at is not None and utc(job.next_attempt_at) > now):
            return
        job.attempts += 1
        terminal = job.attempts >= policy.max_attempts
        session.add(
            ProcessingError(
                raw_id=raw_id,
                attempt=job.attempts,
                occurred_at=now,
                terminal=terminal,
                error_type=type(error).__name__[:128],
            )
        )
        if not terminal:
            delay = min(86400, policy.retry_seconds * 2 ** (job.attempts - 1))
            job.next_attempt_at = now + timedelta(seconds=delay)
            job.published_until = None
            return
        raw = session.get_one(RawEvent, raw_id)
        run = session.get(ScenarioRun, raw.run_id, with_for_update=True) if raw.run_id else None
        session.delete(job)
        if run is not None:
            mark_completed(session, run)
