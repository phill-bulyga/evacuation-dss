import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.monitoring.auth import COOKIE, check_origin, principal_for
from app.db.monitoring import (
    EnvironmentState,
    MonitoringSource,
    MonitoringZone,
    ProcessedEvent,
    ProcessingError,
    RawEvent,
    RejectedEvent,
    ScenarioRun,
    SourceRuntime,
)
from app.db.session import SessionLocal

router = APIRouter()


def fingerprint() -> tuple[object, ...]:
    with SessionLocal() as session:
        counters = session.execute(
            select(
                select(func.max(RawEvent.id)).scalar_subquery(),
                select(func.max(EnvironmentState.id)).scalar_subquery(),
                select(func.max(ProcessingError.id)).scalar_subquery(),
                select(func.max(RejectedEvent.id)).scalar_subquery(),
                select(func.count()).select_from(ProcessedEvent).scalar_subquery(),
                select(func.count()).select_from(MonitoringZone).scalar_subquery(),
                select(func.max(SourceRuntime.last_contact_at)).scalar_subquery(),
            )
        ).one()
        sources = session.execute(
            select(
                MonitoringSource.source_id, MonitoringSource.active, MonitoringSource.definition
            ).order_by(MonitoringSource.source_id)
        ).all()
        runs = session.execute(
            select(ScenarioRun.id, ScenarioRun.cursor, ScenarioRun.status)
            .order_by(ScenarioRun.started_at.desc())
            .limit(20)
        ).all()
        return tuple(counters), sources, runs


def can_read(socket: WebSocket) -> bool:
    with SessionLocal() as session:
        return principal_for(socket, session) is not None


@router.websocket("/ws/monitoring")
async def live(socket: WebSocket) -> None:
    if not check_origin(socket, required=COOKIE in socket.cookies):
        await socket.close(code=1008)
        return
    try:
        if not await run_in_threadpool(can_read, socket):
            await socket.close(code=1008)
            return
    except SQLAlchemyError:
        await socket.close(code=1013)
        return
    await socket.accept()
    previous: tuple[object, ...] | None = None
    revision = 0
    idle_ticks = 0
    try:
        while True:
            if not await run_in_threadpool(can_read, socket):
                await socket.close(code=1008, reason="Session expired or revoked")
                return
            current = await run_in_threadpool(fingerprint)
            idle_ticks += 1
            if previous != current:
                idle_ticks = 0
                revision += 1
                previous = current
                await socket.send_json(
                    {
                        "version": "1.0",
                        "type": "refresh",
                        "revision": revision,
                        "at": datetime.now(UTC).isoformat(),
                    }
                )
            elif idle_ticks >= 10:
                idle_ticks = 0
                await socket.send_json({"version": "1.0", "type": "heartbeat"})
            try:
                await asyncio.wait_for(socket.receive_text(), timeout=2)
                await asyncio.sleep(2)
            except TimeoutError:
                continue
    except (WebSocketDisconnect, OSError):
        return
    except SQLAlchemyError:
        await socket.close(code=1013)
