import os
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError
from sqlalchemy import Engine, func, select
from sqlalchemy import event as sqlalchemy_event
from sqlalchemy.orm import Session

from app.db.monitoring import (
    EnvironmentState,
    ProcessedEvent,
    ProcessingError,
    ProcessingJob,
    RawEvent,
)
from app.monitoring.delivery import DeliveryPolicy, relay
from app.monitoring.fusion import FusionPolicy
from app.monitoring.redis_stream import GROUP, StreamQueue, handle, redis_client
from app.monitoring.worker import process_message, process_one

BASE = "/api/v1/monitoring"
POLICY = DeliveryPolicy(reclaim_idle_ms=1, republish_seconds=1, retry_seconds=2, max_attempts=2)


@pytest.fixture(scope="module")
def broker(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Redis]:
    binary = os.environ.get("MONITORING_TEST_REDIS_BINARY")
    if binary is None:
        pytest.skip("Set MONITORING_TEST_REDIS_BINARY for the standalone Redis integration tests")
    location = tmp_path_factory.mktemp("redis")
    # Keep the absolute socket path below the macOS Unix-socket length limit.
    link = Path("/tmp") / f"evac-redis-{uuid4().hex[:10]}.sock"
    logfile = location / "redis.log"
    with logfile.open("wb") as output:
        process = subprocess.Popen(
            [
                binary,
                "--port",
                "0",
                "--unixsocket",
                str(link),
                "--unixsocketperm",
                "700",
                "--save",
                "",
                "--appendonly",
                "no",
                "--dir",
                str(location),
            ],
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    redis = redis_client(f"unix://{link}")
    try:
        deadline = monotonic() + 5
        while True:
            try:
                redis.ping()
                break
            except ConnectionError:
                if process.poll() is not None or monotonic() >= deadline:
                    pytest.fail(f"Standalone Redis did not start:\n{logfile.read_text()}")
                sleep(0.02)
        yield redis
    finally:
        redis.close()
        process.terminate()
        process.wait(timeout=5)
        link.unlink(missing_ok=True)


def setup_event(client: TestClient) -> int:
    source = client.post(
        f"{BASE}/sources",
        json={
            "source_id": "sensor",
            "name": "sensor",
            "modality": "sensor",
            "location": {"type": "Point", "coordinates": [39, 47]},
        },
    )
    assert source.status_code == 201
    zone = client.post(
        f"{BASE}/zones",
        json={
            "zone_id": "area",
            "name": "area",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[38, 46], [40, 46], [40, 48], [38, 48], [38, 46]]],
            },
        },
    )
    assert zone.status_code == 201
    response = client.post(
        f"{BASE}/events",
        json={
            "source_id": "sensor",
            "event_id": "event",
            "schema_version": "1.0",
            "modality": "sensor",
            "event_time": datetime.now(UTC).isoformat(),
            "measurements": [{"parameter": "temperature", "value": 25, "unit": "degC"}],
        },
    )
    assert response.status_code == 202
    return int(response.json()["raw_id"])


def queue_for(broker: Redis) -> StreamQueue:
    queue = StreamQueue(broker, f"test:monitoring:{uuid4().hex}", "original", POLICY)
    queue.ensure_group()
    return queue


def test_commit_before_ack_creates_only_one_revision(
    api_client: tuple[TestClient, Engine],
    broker: Redis,
) -> None:
    client, engine = api_client
    raw_id = setup_event(client)
    queue = queue_for(broker)
    now = datetime.now(UTC)
    with Session(engine) as session:
        assert relay(session, now, POLICY, queue.send, queue.remaining_capacity()) == 1
    (message,) = queue.read()

    def committed_then_interrupted(key: int) -> None:
        with Session(engine) as session:
            assert process_one(session, raw_id=key)
        raise RuntimeError("interrupted before ACK")

    with pytest.raises(RuntimeError, match="before ACK"):
        handle(queue, message, committed_then_interrupted)
    assert broker.xpending(queue.stream, GROUP)["pending"] == 1
    replacement = StreamQueue(broker, queue.stream, "replacement", POLICY)
    sleep(0.02)
    (claimed,) = replacement.read()
    assert claimed == message
    with Session(engine) as session:
        handle(replacement, claimed, lambda key: process_one(session, raw_id=key))
        assert session.scalar(select(func.count()).select_from(EnvironmentState)) == 1
        assert session.get(ProcessedEvent, raw_id) is not None
    assert broker.xpending(queue.stream, GROUP)["pending"] == 0
    assert broker.xlen(queue.stream) == 0


def test_broker_loss_republishes_from_durable_outbox(
    api_client: tuple[TestClient, Engine],
    broker: Redis,
) -> None:
    client, engine = api_client
    raw_id = setup_event(client)
    queue = queue_for(broker)
    now = datetime.now(UTC)
    with Session(engine) as session:
        assert relay(session, now, POLICY, queue.send, queue.remaining_capacity()) == 1
        # A missing stream models loss of broker state, including the consumer group.
        broker.delete(queue.stream)
        queue.ensure_group()
        assert relay(session, now, POLICY, queue.send, queue.remaining_capacity()) == 0
        assert queue.read() == []
        assert (
            relay(
                session, now + timedelta(seconds=1), POLICY, queue.send, queue.remaining_capacity()
            )
            == 1
        )
        (message,) = queue.read()
        assert message.raw_id == raw_id
        handle(queue, message, lambda key: process_one(session, raw_id=key))
        assert session.get(ProcessingJob, raw_id) is None


def test_crash_after_xadd_retries_without_duplicate_results(
    api_client: tuple[TestClient, Engine],
    broker: Redis,
) -> None:
    client, engine = api_client
    raw_id = setup_event(client)
    queue = queue_for(broker)
    now = datetime.now(UTC)

    def fail_commit(_session: Session) -> None:
        raise RuntimeError("commit interrupted")

    with Session(engine) as session:
        sqlalchemy_event.listen(session, "before_commit", fail_commit, once=True)
        with pytest.raises(RuntimeError, match="commit interrupted"):
            relay(session, now, POLICY, queue.send, queue.remaining_capacity())
    with Session(engine) as session:
        assert relay(session, now, POLICY, queue.send, queue.remaining_capacity()) == 1
        messages = queue.read()
        assert [row.raw_id for row in messages] == [raw_id, raw_id]
        for item in messages:
            handle(queue, item, lambda key: process_one(session, raw_id=key))
        assert session.scalar(select(func.count()).select_from(EnvironmentState)) == 1


def test_retry_with_delay_and_terminal_diagnostics(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    raw_id = setup_event(client)
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        # Corrupt a stored fixture to exercise errors the admission rules normally reject.
        session.get_one(RawEvent, raw_id).payload = {}
    with Session(engine) as session:
        process_message(session, raw_id, FusionPolicy(), POLICY, now)
        process_message(session, raw_id, FusionPolicy(), POLICY, now)
        process_message(session, raw_id, FusionPolicy(), POLICY, now + timedelta(seconds=2))
        assert session.get(ProcessingJob, raw_id) is None
        assert session.get(ProcessedEvent, raw_id) is None
        rows = list(session.scalars(select(ProcessingError).order_by(ProcessingError.attempt)))
        assert [(row.attempt, row.terminal) for row in rows] == [(1, False), (2, True)]
    assert client.get(f"{BASE}/health").json()["terminal_errors"] == 1
    response = client.get(f"{BASE}/processing-errors")
    assert response.json()[0]["raw_id"] == raw_id and response.json()[0]["terminal"] is True


def test_unavailable_broker_keeps_database_acceptance_and_outbox(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, engine = api_client
    from app.core.settings import settings

    url = f"unix:///tmp/evac-unavailable-{uuid4().hex}.sock"
    monkeypatch.setattr(settings, "monitoring_redis_url", url)
    raw_id = setup_event(client)
    assert client.get("/health").status_code == 200
    assert client.get(f"{BASE}/health").status_code == 503
    with redis_client(url) as unavailable, Session(engine) as session:
        queue = StreamQueue(unavailable, "stream", "worker", POLICY)
        with pytest.raises(ConnectionError):
            relay(session, datetime.now(UTC), POLICY, queue.send, capacity=1)
        assert session.get_one(ProcessingJob, raw_id).published_until is None


def test_database_error_keeps_pending_and_allows_retry(
    api_client: tuple[TestClient, Engine],
    broker: Redis,
) -> None:
    from sqlalchemy.exc import OperationalError

    client, engine = api_client
    raw_id = setup_event(client)
    queue = queue_for(broker)
    now = datetime.now(UTC)
    with Session(engine) as session:
        assert relay(session, now, POLICY, queue.send, capacity=0) == 0
        assert relay(session, now, POLICY, queue.send, capacity=1) == 1
    (message,) = queue.read()

    def fail_commit(_session: Session) -> None:
        raise OperationalError("COMMIT", None, RuntimeError("simulated database outage"))

    def apply(key: int) -> None:
        with Session(engine) as session:
            process_message(session, key, FusionPolicy(), POLICY, now)

    with Session(engine) as session:
        sqlalchemy_event.listen(session, "before_commit", fail_commit, once=True)
        with pytest.raises(OperationalError):
            handle(
                queue,
                message,
                lambda key: process_message(session, key, FusionPolicy(), POLICY, now),
            )
        assert session.get(ProcessingJob, raw_id) is not None
        assert session.get(ProcessedEvent, raw_id) is None
        assert session.scalar(select(func.count()).select_from(ProcessingError)) == 0
    assert broker.xpending(queue.stream, GROUP)["pending"] == 1
    sleep(0.02)
    restarted = StreamQueue(broker, queue.stream, "after-failure", POLICY)
    (replay,) = restarted.read()
    handle(restarted, replay, apply)
    with Session(engine) as session:
        assert session.get(ProcessedEvent, raw_id) is not None
    assert broker.xpending(queue.stream, GROUP)["pending"] == 0
