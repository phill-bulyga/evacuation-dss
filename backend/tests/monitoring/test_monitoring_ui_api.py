from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"


def test_dashboard_statistics_and_history_keep_data_scopes(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    for source, dataset in (("official", None), ("sandbox", "trial")):
        response = client.post(
            f"{BASE}/sources",
            json={
                "source_id": source,
                "name": source,
                "modality": "report",
                "synthetic_dataset": dataset,
            },
        )
        assert response.status_code == 201
        response = client.post(
            f"{BASE}/events",
            json={
                "source_id": source,
                "event_id": "notice",
                "modality": "report",
                "schema_version": "1.0",
                "event_time": datetime.now(UTC).isoformat(),
                "category": "road",
                "message": "road closed",
            },
        )
        assert response.status_code == 202, response.text
    with Session(engine) as session:
        assert process_one(session)
        assert process_one(session)
    stats = client.get(f"{BASE}/statistics").json()
    assert stats["received"] == stats["processed"] == stats["last_minute"] == 1
    assert stats["latency_sample"] == 1 and stats["latency_median_ms"] >= 0
    assert sum(row["count"] for row in stats["buckets"]) == 1
    found = client.get(
        f"{BASE}/events", params={"dataset": "synthetic:trial", "q": "CLOSED"}
    ).json()
    assert len(found) == 1 and found[0]["event"]["source_id"] == "sandbox"
    result = client.get(f"{BASE}/events/{found[0]['raw_id']}")
    assert result.json()["processed_at"] is not None and result.json()["synthetic"]
    assert (
        client.get(f"{BASE}/events", params={"dataset": "live", "source_id": "sandbox"}).json()
        == []
    )
    assert client.get(f"{BASE}/events", params={"modality": "telemetry"}).json() == []


def test_websocket_refresh_message_is_versioned_and_origin_checked(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.monitoring import live

    client, engine = api_client
    monkeypatch.setattr(live, "SessionLocal", lambda: Session(engine))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/monitoring", headers={"origin": "https://else.invalid"}):
            pytest.fail("Unexpected origin accepted")
    with client.websocket_connect("/ws/monitoring", headers={"origin": "http://testserver"}) as ws:
        first = ws.receive_json()
        assert first["version"] == "1.0" and first["type"] == "refresh"
        source = client.post(
            f"{BASE}/sources",
            json={
                "source_id": "ui",
                "name": "ui",
                "modality": "sensor",
            },
        )
        assert source.status_code == 201
        ws.send_text("poll")
        second = ws.receive_json()
        assert second["revision"] == first["revision"] + 1
