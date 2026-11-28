import logging
import signal
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4

from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.monitoring import MonitoringSource, ProcessedEvent, ProcessingJob, RawEvent, ScenarioRun
from app.monitoring.delivery import DeliveryPolicy, failed, job_due, lock_processing, relay
from app.monitoring.fusion import FusionPolicy
from app.monitoring.preprocessing import normalize
from app.monitoring.redis_stream import StreamQueue, handle, redis_client
from app.monitoring.scenario_jobs import advance, mark_completed
from app.monitoring.schemas import SourceCreate, parse_event
from app.monitoring.state_store import observation, update_states
from app.monitoring.synchronization import utc
from app.monitoring.validation import measurements

log = logging.getLogger(__name__)
METHOD_VERSION = "normalization-1.0"


def process_one(
    session: Session,
    policy: FusionPolicy | None = None,
    *,
    raw_id: int | None = None,
    now: datetime | None = None,
) -> bool:
    with session.begin():
        lock_processing(session)
        query = select(ProcessingJob).where(job_due(now or datetime.now(UTC)))
        if raw_id is not None:
            query = query.where(ProcessingJob.raw_id == raw_id)
        job = session.scalar(query.order_by(ProcessingJob.raw_id).limit(1).with_for_update())
        if job is None:
            return False
        raw = session.get_one(RawEvent, job.raw_id)
        run = session.get(ScenarioRun, raw.run_id, with_for_update=True) if raw.run_id else None
        event = parse_event(raw.payload)
        if session.get(ProcessedEvent, raw.id) is None:
            source = SourceCreate.model_validate(
                raw.source_snapshot or session.get_one(MonitoringSource, raw.source_id).definition
            )
            effective = (
                event
                if event.location is not None
                else event.model_copy(update={"location": source.location})
            )
            values = measurements(event)
            expected = set(source.expected_parameters)
            completeness = (
                len(expected.intersection(value.parameter for value in values)) / len(expected)
                if expected
                else None
            )
            row = ProcessedEvent(
                raw_id=raw.id,
                method_version=METHOD_VERSION,
                payload={
                    "event": effective.model_dump(mode="json"),
                    "source_reliability": source.reliability,
                    "measurements": [normalize(item) for item in values],
                    "completeness": completeness,
                    "expected_parameters": sorted(expected),
                },
            )
            effective_policy = (
                FusionPolicy.model_validate(run.fusion_policy) if run else policy or FusionPolicy()
            )
            reference_time = utc(raw.logical_received_at or raw.received_at)
            updates = update_states(
                session,
                observation(row),
                source,
                reference_time,
                effective_policy,
                run_id=raw.run_id,
            )
            row.payload["windows"] = [update.model_dump(mode="json") for update in updates]
            row.processed_at = datetime.now(UTC)
            session.add(row)
        session.delete(job)
        if run is not None:
            mark_completed(session, run)
    return True


def process_message(
    session: Session,
    raw_id: int,
    policy: FusionPolicy,
    delivery: DeliveryPolicy,
    now: datetime,
) -> None:
    try:
        process_one(session, policy, raw_id=raw_id, now=now)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        # process_one already rolled back. Transport or DB errors go to the outer loop.
        failed(session, raw_id, exc, now, delivery)
        log.warning("Monitoring job %s failed (%s)", raw_id, type(exc).__name__)


def main() -> None:
    from app.core.settings import settings
    from app.db.session import SessionLocal

    logging.basicConfig(level=logging.INFO)
    stop = Event()

    def request_stop(_signal: int, _frame: object) -> None:
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, request_stop)
    delivery = settings.monitoring_delivery
    queue = (
        StreamQueue(
            redis_client(settings.monitoring_redis_url),
            settings.monitoring_stream,
            uuid4().hex,
            delivery,
        )
        if settings.monitoring_redis_url
        else None
    )
    group_ready = False

    def apply(raw_id: int) -> None:
        with SessionLocal() as session:
            process_message(
                session, raw_id, settings.monitoring_fusion, delivery, datetime.now(UTC)
            )

    try:
        while not stop.is_set():
            try:
                with SessionLocal() as session:
                    emitted = advance(
                        session,
                        datetime.now(UTC),
                        max_future_seconds=settings.monitoring_max_future_seconds,
                    )
                if queue is None:
                    with SessionLocal() as session:
                        processed = process_one(session, settings.monitoring_fusion)
                    if not (emitted or processed):
                        stop.wait(0.25)
                    continue
                if not group_ready:
                    queue.ensure_group()
                    group_ready = True
                with SessionLocal() as session:
                    published = relay(
                        session, datetime.now(UTC), delivery, queue.send, queue.remaining_capacity()
                    )
                messages = queue.read()
                for message in messages:
                    if stop.is_set():
                        break
                    handle(queue, message, apply)
                if not (emitted or published or messages):
                    stop.wait(0.25)
            except RedisError as exc:
                group_ready = False
                log.warning("Monitoring broker operation failed (%s)", type(exc).__name__)
                stop.wait(2)
            except SQLAlchemyError as exc:
                log.warning("Monitoring database operation failed (%s)", type(exc).__name__)
                stop.wait(2)
    finally:
        if queue is not None:
            queue.client.close()


if __name__ == "__main__":
    main()
