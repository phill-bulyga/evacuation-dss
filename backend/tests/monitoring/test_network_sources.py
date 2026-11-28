import json
import os
import socket
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from pydantic import ValidationError
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.monitoring.adapters.base import TransportFailure
from app.monitoring.adapters.mqtt import MQTTSourceAdapter
from app.monitoring.adapters.rest import RESTSourceAdapter
from app.monitoring.connections import MQTTEndpoint, RESTEndpoint
from app.monitoring.schemas import SourceCreate
from app.monitoring.source_runtime import SourceSink, SourceStopped

BASE = "/api/v1/monitoring"


def envelope(source_id: str, event_id: str = "one") -> dict[str, Any]:
    return {
        "source_id": source_id,
        "event_id": event_id,
        "schema_version": "1.0",
        "modality": "sensor",
        "event_time": datetime.now(UTC).isoformat(),
        "measurements": [{"parameter": "temperature", "value": 25, "unit": "degC"}],
    }


def configure(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, endpoint: RESTEndpoint | MQTTEndpoint
) -> SourceCreate:
    from app.core.settings import settings

    monkeypatch.setattr(settings, "monitoring_connectors", {"approved": endpoint})
    result = client.post(
        f"{BASE}/sources",
        json={
            "source_id": endpoint.source_id,
            "name": "connector",
            "modality": "sensor",
            "connection_config": {"type": endpoint.type, "connector_id": "approved"},
        },
    )
    assert result.status_code == 201, result.text
    assert result.json()["status"] == "degraded"
    return SourceCreate.model_validate(result.json()["source"])


def sink(engine: Engine, source: SourceCreate) -> SourceSink:
    return SourceSink(
        sessionmaker(engine),
        source,
        max_event_bytes=4096,
        max_import_items=10,
        max_future_seconds=60,
    )


def test_network_sources_use_only_operator_allowlist_and_separate_test_data(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, engine = api_client
    source = configure(
        client,
        monkeypatch,
        RESTEndpoint(
            type="rest",
            source_id="sensor",
            url="https://source.invalid/measurements",
            token="secret-test-placeholder",
            poll_seconds=1,
        ),
    )
    assert source.synthetic_dataset == "approved"
    assert "secret-test-placeholder" not in client.get(f"{BASE}/sources/sensor").text
    other = client.post(
        f"{BASE}/sources",
        json={
            "source_id": "other",
            "name": "other",
            "modality": "sensor",
            "connection_config": {"type": "rest", "connector_id": "approved"},
        },
    )
    assert other.status_code == 422
    assert client.post(f"{BASE}/events", json=envelope("sensor")).status_code == 422
    collector = sink(engine, source)
    payload = json.dumps(envelope("sensor")).encode()
    collector.receive(payload)
    collector.receive(payload)
    status = client.get(f"{BASE}/sources/sensor").json()
    assert status["status"] == "active" and status["event_count"] == status["duplicate_count"] == 1
    (item,) = client.get(f"{BASE}/events").json()
    assert item["synthetic"] is True
    collector.receive(json.dumps(envelope("other")).encode())
    assert client.get(f"{BASE}/sources/sensor").json()["rejected_count"] == 1
    for _ in range(3):
        collector.failure("timeout")
    assert client.get(f"{BASE}/sources/sensor").json()["status"] == "unavailable"
    patched = client.patch(f"{BASE}/sources/sensor", json={"name": "renamed"})
    assert patched.status_code == 200 and patched.json()["source"]["name"] == "renamed"
    with pytest.raises(SourceStopped):
        collector.receive(payload)
    assert client.post(f"{BASE}/sources/sensor/deactivate").json()["status"] == "inactive"


def test_rest_rejects_redirect_and_body_over_limit(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, engine = api_client
    endpoint = RESTEndpoint(type="rest", source_id="sensor", url="http://source.invalid/x")
    source = configure(client, monkeypatch, endpoint)
    adapter = RESTSourceAdapter(endpoint, sink(engine, source), max_bytes=8)
    visited = []

    def server(request: httpx.Request) -> httpx.Response:
        visited.append(str(request.url))
        return httpx.Response(301, headers={"Location": "http://destination.invalid/redirect"})

    with httpx.Client(transport=httpx.MockTransport(server), follow_redirects=False) as transport:
        with pytest.raises(TransportFailure, match="http_301"):
            adapter.fetch(transport, Event())
    assert visited == ["http://source.invalid/x"]
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, stream=httpx.ByteStream(b"0123456789"))
        )
    ) as transport:
        with pytest.raises(TransportFailure, match="body_too_large"):
            adapter.fetch(transport, Event())


def test_no_cleartext_credentials_or_wildcard_subscription() -> None:
    with pytest.raises(ValidationError, match="require HTTPS"):
        RESTEndpoint(type="rest", source_id="s", url="http://127.0.0.1/", token="placeholder")
    with pytest.raises(ValidationError, match="exact topic"):
        MQTTEndpoint(type="mqtt", source_id="s", host="localhost", topic="test/#")
    with pytest.raises(ValidationError, match="require TLS"):
        MQTTEndpoint(
            type="mqtt",
            source_id="s",
            host="localhost",
            topic="test",
            tls=False,
            username="user",
            password="placeholder",
        )


@pytest.mark.skipif(
    not os.environ.get("MONITORING_TEST_NETWORK"), reason="local socket tests opt-in"
)
def test_rest_poll_reaches_local_server_and_commits(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, engine = api_client
    body = json.dumps([envelope("rest-source")]).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        serving = Thread(target=server.serve_forever, daemon=True)
        serving.start()
        stop = Event()
        try:
            endpoint = RESTEndpoint(
                type="rest",
                source_id="rest-source",
                url=f"http://127.0.0.1:{server.server_port}/observations",
            )
            source = configure(client, monkeypatch, endpoint)
            receiver = sink(engine, source)
            original = receiver.receive

            def receive(content: bytes, *, batch: bool = False) -> None:
                original(content, batch=batch)
                stop.set()

            monkeypatch.setattr(receiver, "receive", receive)
            adapter = RESTSourceAdapter(endpoint, receiver, 8192)
            polling = Thread(target=adapter.run, args=(stop,), daemon=True)
            polling.start()
            finished = stop.wait(5)
            stop.set()
            polling.join(timeout=6)
            assert finished and not polling.is_alive()
            assert client.get(f"{BASE}/sources/rest-source").json()["event_count"] == 1
        finally:
            server.shutdown()
            serving.join(timeout=2)


@pytest.fixture
def mqtt_port(tmp_path: Path) -> Iterator[int]:
    binary = os.environ.get("MONITORING_TEST_MOSQUITTO_BINARY")
    if not binary:
        pytest.skip("Set MONITORING_TEST_MOSQUITTO_BINARY to run local MQTT broker tests")
    with socket.socket() as guard:
        guard.bind(("127.0.0.1", 0))
        port = guard.getsockname()[1]
    config = tmp_path / "mosquitto.conf"
    config.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n")
    log_path = tmp_path / "broker.log"
    with log_path.open("w") as output:
        broker = subprocess.Popen(
            [binary, "-c", str(config)],
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    deadline = monotonic() + 5
    try:
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                if broker.poll() is not None or monotonic() >= deadline:
                    pytest.fail(f"MQTT broker did not start:\n{log_path.read_text()}")
                sleep(0.01)
        yield port
    finally:
        broker.terminate()
        broker.wait(timeout=5)


def test_mqtt_qos1_redelivers_when_database_write_fails(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
    mqtt_port: int,
) -> None:
    client, engine = api_client
    endpoint = MQTTEndpoint(
        type="mqtt",
        source_id="meter",
        host="127.0.0.1",
        port=mqtt_port,
        tls=False,
        topic="test/meter",
    )
    source = configure(client, monkeypatch, endpoint)
    receiver = sink(engine, source)
    subscribed, committed, stop = Event(), Event(), Event()
    contact, receive = receiver.contact, receiver.receive
    attempts = []

    def mark_contact(*, reset: bool = True) -> None:
        contact(reset=reset)
        subscribed.set()

    def record(body: bytes, *, batch: bool = False) -> None:
        attempts.append(body)
        if len(attempts) == 1:
            raise OperationalError("INSERT", None, RuntimeError("simulated DB failure"))
        receive(body, batch=batch)
        committed.set()

    monkeypatch.setattr(receiver, "contact", mark_contact)
    monkeypatch.setattr(receiver, "receive", record)
    adapter = MQTTSourceAdapter(endpoint, receiver, "approved")
    thread = Thread(target=adapter.run, args=(stop,), daemon=True)
    thread.start()
    publisher = mqtt.Client(CallbackAPIVersion.VERSION2)
    try:
        assert subscribed.wait(5)
        publisher.connect("127.0.0.1", mqtt_port)
        publisher.loop_start()
        publish = publisher.publish(endpoint.topic, json.dumps(envelope("meter")), qos=1)
        publish.wait_for_publish(timeout=5)
        assert committed.wait(8)
        assert len(attempts) == 2 and attempts[0] == attempts[1]
    finally:
        stop.set()
        publisher.disconnect()
        publisher.loop_stop()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert client.get(f"{BASE}/sources/meter").json()["event_count"] == 1


def test_accepted_event_keeps_source_snapshot_after_edit(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sqlalchemy.orm import Session

    from app.monitoring.worker import process_one

    client, engine = api_client
    source = configure(
        client,
        monkeypatch,
        RESTEndpoint(
            type="rest",
            source_id="snap",
            url="https://source.invalid/",
        ),
    )
    changed = client.patch(
        f"{BASE}/sources/snap",
        json={
            "location": {"type": "Point", "coordinates": [39, 47]},
        },
    )
    source = SourceCreate.model_validate(changed.json()["source"])
    zone = client.post(
        f"{BASE}/zones",
        json={
            "zone_id": "area",
            "name": "Area",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[38, 46], [40, 46], [40, 48], [38, 48], [38, 46]]],
            },
        },
    )
    assert zone.status_code == 201
    sink(engine, source).receive(json.dumps(envelope("snap")).encode())
    assert (
        client.patch(
            f"{BASE}/sources/snap",
            json={
                "connection_config": None,
                "synthetic_dataset": None,
                "location": None,
            },
        ).status_code
        == 200
    )
    with Session(engine) as session:
        assert process_one(session)
    assert client.get(f"{BASE}/states/latest").json() == []
    states = client.get(f"{BASE}/states/latest", params={"dataset": "synthetic:approved"}).json()
    assert states[0]["zone_id"] == "area"
