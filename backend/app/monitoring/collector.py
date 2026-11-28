import logging
import signal
from dataclasses import dataclass
from threading import Event, Thread

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.settings import settings
from app.db.monitoring import MonitoringSource
from app.db.session import SessionLocal
from app.monitoring.adapters.base import NetworkAdapter
from app.monitoring.adapters.mqtt import MQTTSourceAdapter
from app.monitoring.adapters.rest import RESTSourceAdapter
from app.monitoring.connections import RESTEndpoint
from app.monitoring.schemas import SourceCreate
from app.monitoring.source_runtime import SourceSink, SourceStopped

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Collection:
    source: SourceCreate
    stop: Event
    thread: Thread


def configured_sources() -> dict[str, SourceCreate]:
    if not settings.monitoring_connectors:
        return {}
    allowed = {item.source_id for item in settings.monitoring_connectors.values()}
    with SessionLocal() as db:
        rows = db.scalars(
            select(MonitoringSource)
            .where(
                MonitoringSource.active,
                MonitoringSource.run_id.is_(None),
                MonitoringSource.source_id.in_(allowed),
            )
            .order_by(MonitoringSource.source_id)
        )
        definitions = [SourceCreate.model_validate(row.definition) for row in rows]
    return {
        source.source_id: source for source in definitions if source.connection_config is not None
    }


def start(source: SourceCreate) -> Collection | None:
    reference = source.connection_config
    if reference is None:
        return None
    endpoint = settings.monitoring_connectors.get(reference.connector_id)
    if (
        endpoint is None
        or endpoint.type != reference.type
        or endpoint.source_id != source.source_id
    ):
        return None
    if endpoint.data_class == "test" and source.synthetic_dataset != reference.connector_id:
        return None
    sink = SourceSink(
        SessionLocal,
        source,
        max_event_bytes=settings.monitoring_max_event_bytes,
        max_import_items=settings.monitoring_max_import_items,
        max_future_seconds=settings.monitoring_max_future_seconds,
    )
    adapter: NetworkAdapter
    if isinstance(endpoint, RESTEndpoint):
        adapter = RESTSourceAdapter(endpoint, sink, settings.monitoring_max_import_bytes)
    else:
        adapter = MQTTSourceAdapter(endpoint, sink, reference.connector_id)
    stop = Event()

    def run() -> None:
        try:
            adapter.run(stop)
        except Exception as exc:
            # Unexpected failures must remain diagnosable without logging URL or credentials.
            log.warning(
                "Monitoring collector %s stopped (%s)", source.source_id, type(exc).__name__
            )
            try:
                sink.failure("adapter_failure")
            except (SourceStopped, SQLAlchemyError):
                pass

    thread = Thread(target=run, name=f"monitoring-{source.source_id}", daemon=True)
    thread.start()
    return Collection(source, stop, thread)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    stop = Event()

    def shutdown(_signal: int, _frame: object) -> None:
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, shutdown)
    collectors: dict[str, Collection] = {}
    try:
        while not stop.is_set():
            try:
                sources = configured_sources()
                for key, item in list(collectors.items()):
                    if not item.thread.is_alive():
                        del collectors[key]
                    elif sources.get(key) != item.source:
                        item.stop.set()
                for key, source in sources.items():
                    if stop.is_set() or len(collectors) >= settings.monitoring_max_collectors:
                        break
                    if key not in collectors and (started := start(source)) is not None:
                        collectors[key] = started
            except SQLAlchemyError as exc:
                log.warning("Collector registry check failed (%s)", type(exc).__name__)
            stop.wait(1)
    finally:
        for item in collectors.values():
            item.stop.set()
        for item in collectors.values():
            item.thread.join(timeout=1)


if __name__ == "__main__":
    main()
