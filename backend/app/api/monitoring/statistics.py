from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import case, func, literal_column, select

from app.api.dependencies import SessionDependency
from app.api.monitoring.filters import in_dataset
from app.db.monitoring import ProcessedEvent, RawEvent, RejectedEvent
from app.monitoring.schemas import Contract
from app.monitoring.synchronization import utc

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class Bucket(Contract):
    start: datetime
    count: int


class Statistics(Contract):
    scope: str
    received: int
    processed: int
    rejected_global: int
    last_minute: int
    latency_median_ms: float | None
    latency_sample: int
    buckets: list[Bucket]


class RejectedView(Contract):
    id: int
    received_at: datetime
    reason: str
    run_id: str | None
    import_id: int | None


@router.get("/statistics")
def stats(
    session: SessionDependency, dataset: Annotated[str, Query(max_length=160)] = "live"
) -> Statistics:
    now = datetime.now(UTC)
    minute = now.replace(second=0, microsecond=0)
    start = minute - timedelta(minutes=11)
    scope = in_dataset(dataset, session)
    received = session.scalar(select(func.count()).select_from(RawEvent).where(scope)) or 0
    processed = (
        session.scalar(
            select(func.count())
            .select_from(ProcessedEvent)
            .join(RawEvent, RawEvent.id == ProcessedEvent.raw_id)
            .where(scope)
        )
        or 0
    )
    last_minute = (
        session.scalar(
            select(func.count())
            .select_from(RawEvent)
            .where(
                scope,
                RawEvent.received_at >= now - timedelta(minutes=1),
                RawEvent.received_at <= now,
            )
        )
        or 0
    )
    rejected = session.scalar(select(func.count()).select_from(RejectedEvent)) or 0
    slot = case(
        *(
            (RawEvent.received_at >= start + timedelta(minutes=index), index)
            for index in range(11, 0, -1)
        ),
        else_=0,
    )
    distribution = {
        index: count
        for index, count in session.execute(
            select(slot, func.count())
            .where(scope, RawEvent.received_at >= start, RawEvent.received_at <= now)
            .group_by(literal_column("1"))
        )
    }
    sample = session.execute(
        select(RawEvent.received_at, ProcessedEvent.processed_at)
        .join(RawEvent, RawEvent.id == ProcessedEvent.raw_id)
        .where(scope, ProcessedEvent.processed_at.is_not(None))
        .order_by(RawEvent.id.desc())
        .limit(200)
    )
    elapsed = [
        max(0, (utc(finished) - utc(first)).total_seconds() * 1000)
        for first, finished in sample
        if finished is not None
    ]
    return Statistics(
        scope=dataset,
        received=received,
        processed=processed,
        rejected_global=rejected,
        last_minute=last_minute,
        latency_median_ms=median(elapsed) if elapsed else None,
        latency_sample=len(elapsed),
        buckets=[
            Bucket(start=start + timedelta(minutes=i), count=distribution.get(i, 0))
            for i in range(12)
        ],
    )


@router.get("/rejected-events")
def rejections(
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before: Annotated[int | None, Query(gt=0)] = None,
    run_id: Annotated[str | None, Query(max_length=36)] = None,
) -> list[RejectedView]:
    query = select(RejectedEvent).order_by(RejectedEvent.id.desc()).limit(limit)
    if before is not None:
        query = query.where(RejectedEvent.id < before)
    if run_id is not None:
        query = query.where(RejectedEvent.run_id == run_id)
    return [
        RejectedView(
            id=row.id,
            received_at=utc(row.received_at),
            reason=row.reason,
            run_id=row.run_id,
            import_id=row.import_id,
        )
        for row in session.scalars(query)
    ]
