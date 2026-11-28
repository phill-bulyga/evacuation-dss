from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import SessionDependency
from app.api.monitoring.auth import require_operator
from app.core.settings import settings
from app.db.monitoring import MonitoringImport
from app.monitoring.file_adapter import ImportFormat, ImportFormatError, adapt
from app.monitoring.ingestion import IngressContext, Receipt, accept_event, reject
from app.monitoring.schemas import Contract

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class ImportResult(Contract):
    import_id: int
    items: list[Receipt]


def store_import(session: Session, content: bytes, format: ImportFormat) -> ImportResult:
    now = datetime.now(UTC)
    with session.begin():
        record = MonitoringImport(format=format, received_at=now, original=content)
        session.add(record)
        session.flush()
        context = IngressContext(now=now, import_id=record.id)
        items = []
        try:
            entries = adapt(content, format, settings.monitoring_max_import_items)
        except ImportFormatError as exc:
            items.append(reject(session, content, context, str(exc)))
        else:
            for entry in entries:
                if len(entry) > settings.monitoring_max_event_bytes:
                    items.append(reject(session, entry, context, "Event exceeds the size limit"))
                else:
                    items.append(
                        accept_event(
                            session,
                            entry,
                            context,
                            max_future_seconds=settings.monitoring_max_future_seconds,
                        )
                    )
        return ImportResult(import_id=record.id, items=items)


async def receive_file(request: Request, session: Session, format: ImportFormat) -> ImportResult:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > settings.monitoring_max_import_bytes:
            raise HTTPException(413, "File exceeds the configured size limit")
        data.extend(chunk)
    return await run_in_threadpool(store_import, session, bytes(data), format)


@router.post("/imports", status_code=201, dependencies=[Depends(require_operator)])
async def import_file(
    request: Request, session: SessionDependency, format: ImportFormat
) -> ImportResult:
    return await receive_file(request, session, format)


@router.post("/events/batch", status_code=201, dependencies=[Depends(require_operator)])
async def batch(request: Request, session: SessionDependency) -> ImportResult:
    return await receive_file(request, session, "json")
