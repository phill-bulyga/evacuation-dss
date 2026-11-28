from datetime import UTC, datetime
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Query, Response
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import SessionDependency
from app.core.settings import settings
from app.db.monitoring import ProcessingError, ProcessingJob
from app.monitoring.redis_stream import GROUP, redis_client
from app.monitoring.schemas import Contract
from app.monitoring.synchronization import utc

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class QueueHealth(Contract):
    ready: bool
    database: Literal["ok", "unavailable"]
    transport: Literal["redis", "database"]
    broker: Literal["ok", "unavailable", "not_configured"]
    queued: int | None = None
    delayed: int | None = None
    processing_errors: int | None = None
    terminal_errors: int | None = None
    stream_entries: int | None = None
    pending: int | None = None


class ErrorView(Contract):
    id: int
    raw_id: int
    attempt: int
    occurred_at: datetime
    error_type: str
    terminal: bool


@router.get("/health", responses={503: {"model": QueueHealth}})
def health(session: SessionDependency, response: Response) -> QueueHealth:
    url = settings.monitoring_redis_url
    result = QueueHealth(
        ready=False,
        database="unavailable",
        transport="redis" if url else "database",
        broker="unavailable" if url else "not_configured",
    ).model_dump()
    try:
        result["queued"] = session.scalar(select(func.count()).select_from(ProcessingJob))
        result["delayed"] = session.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(ProcessingJob.next_attempt_at > datetime.now(UTC))
        )
        result["processing_errors"] = session.scalar(
            select(func.count()).select_from(ProcessingError)
        )
        result["terminal_errors"] = session.scalar(
            select(func.count()).select_from(ProcessingError).where(ProcessingError.terminal)
        )
        result["database"] = "ok"
    except SQLAlchemyError:
        session.rollback()
    if url:
        try:
            with redis_client(url) as client:
                stream = settings.monitoring_stream
                result["stream_entries"] = client.xlen(stream)
                if result["stream_entries"] or client.exists(stream):
                    groups = cast(list[dict[str, str | int]], client.xinfo_groups(stream))
                    group = next((row for row in groups if row["name"] == GROUP), None)
                    if group is not None:
                        result["pending"] = group["pending"]
                        result["broker"] = "ok"
        except RedisError:
            pass
    result["ready"] = result["database"] == "ok" and result["broker"] != "unavailable"
    if not result["ready"]:
        response.status_code = 503
    return QueueHealth.model_validate(result)


@router.get("/processing-errors")
def processing_errors(
    session: SessionDependency,
    before: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[ErrorView]:
    query = select(ProcessingError).order_by(ProcessingError.id.desc()).limit(limit)
    if before is not None:
        query = query.where(ProcessingError.id < before)
    return [
        ErrorView(
            id=row.id,
            raw_id=row.raw_id,
            attempt=row.attempt,
            occurred_at=utc(row.occurred_at),
            error_type=row.error_type,
            terminal=row.terminal,
        )
        for row in session.scalars(query)
    ]
