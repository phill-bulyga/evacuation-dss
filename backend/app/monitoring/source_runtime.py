from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy.orm import Session

from app.db.monitoring import MonitoringSource, SourceRuntime
from app.monitoring.file_adapter import ImportFormatError, adapt
from app.monitoring.ingestion import IngressContext, accept_event, reject
from app.monitoring.schemas import SourceCreate

SourceStatus = Literal["active", "inactive", "degraded", "unavailable"]


class SourceStopped(Exception):
    pass


class SourceSink:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        source: SourceCreate,
        *,
        max_event_bytes: int,
        max_import_items: int,
        max_future_seconds: int,
    ) -> None:
        self.factory = session_factory
        self.source = source
        self.max_event_bytes = max_event_bytes
        self.max_import_items = max_import_items
        self.max_future_seconds = max_future_seconds

    def _status(self, db: Session) -> SourceRuntime:
        row = db.get(MonitoringSource, self.source.source_id, with_for_update=True)
        if (
            row is None
            or not row.active
            or row.run_id is not None
            or SourceCreate.model_validate(row.definition) != self.source
        ):
            raise SourceStopped
        runtime = db.get(SourceRuntime, row.source_id)
        if runtime is None:
            runtime = SourceRuntime(source_id=row.source_id)
            db.add(runtime)
            db.flush()
        return runtime

    def failure(self, code: str) -> None:
        with self.factory() as db, db.begin():
            runtime = self._status(db)
            runtime.consecutive_failures += 1
            runtime.last_error = code

    def contact(self, *, reset: bool = True) -> None:
        with self.factory() as db, db.begin():
            runtime = self._status(db)
            runtime.last_contact_at = datetime.now(UTC)
            if reset:
                runtime.last_error = None
                runtime.consecutive_failures = 0

    def receive(self, content: bytes, *, batch: bool = False) -> None:
        now = datetime.now(UTC)
        context = IngressContext(now=now, expected_source=self.source)
        with self.factory() as db, db.begin():
            runtime = self._status(db)
            runtime.last_contact_at = now
            runtime.consecutive_failures = 0
            runtime.last_error = None
            try:
                entries = adapt(content, "json", self.max_import_items) if batch else [content]
            except ImportFormatError:
                reject(db, content, context, "Connector did not return valid JSON")
                runtime.rejected += 1
                runtime.last_error = "invalid_payload"
                return
            for entry in entries:
                receipt = (
                    accept_event(db, entry, context, max_future_seconds=self.max_future_seconds)
                    if len(entry) <= self.max_event_bytes
                    else reject(db, b"", context, "Connector message exceeds size limit")
                )
                if receipt.status == "accepted":
                    runtime.accepted += 1
                    runtime.last_valid_at = now
                elif receipt.status == "duplicate":
                    runtime.duplicates += 1
                else:
                    runtime.rejected += 1
                    runtime.last_error = "invalid_payload"
