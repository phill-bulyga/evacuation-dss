from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.monitoring import ProcessingJob, RawEvent, RejectedEvent
from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"
POINT = {"type": "Point", "coordinates": [38.925, 47.221]}


def event(modality: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_id": modality,
        "event_id": "e1",
        "event_time": "2026-01-01T03:00:00+03:00",
        "schema_version": "1.0",
        "modality": modality,
        "metadata": {"synthetic": True},
        **payload,
    }


def register(client: TestClient, modality: str) -> None:
    response = client.post(
        f"{BASE}/sources", json={"source_id": modality, "name": modality, "modality": modality}
    )
    assert response.status_code == 201


@pytest.mark.parametrize(
    ("modality", "payload"),
    [
        ("sensor", {"measurements": [{"parameter": "temperature", "value": 300, "unit": "K"}]}),
        ("geospatial", {"object_id": "road", "category": "road", "location": POINT}),
        ("telemetry", {"object_id": "bus", "location": POINT, "road_status": "restricted"}),
        ("report", {"category": "closure", "message": "Синтетическое сообщение"}),
    ],
)
def test_ingestion_processes_all_modalities(
    api_client: tuple[TestClient, Engine], modality: str, payload: dict[str, Any]
) -> None:
    client, engine = api_client
    register(client, modality)
    body = event(modality, payload)
    accepted = client.post(f"{BASE}/events", json=body)
    assert accepted.status_code == 202, accepted.text
    raw_id = accepted.json()["raw_id"]
    assert client.get(f"{BASE}/events").json()[0]["processed"] is False
    assert client.get(f"{BASE}/events/{raw_id}/processed").status_code == 404
    with Session(engine) as session:
        assert process_one(session)
        assert not process_one(session)
    item = client.get(f"{BASE}/events").json()[0]
    assert item["processed"] is True
    assert item["event"]["event_time"] == "2026-01-01T00:00:00Z"
    assert client.post(f"{BASE}/events", json=body).json()["raw_id"] == raw_id
    processed = client.get(f"{BASE}/events/{raw_id}/processed").json()
    if modality == "sensor":
        (value,) = processed["measurements"]
        assert value["value"] == pytest.approx(26.85)
        assert value["original_value"] == 300
        assert value["unit"] == "degC"


def test_conflict_and_rejection_keep_original_without_extra_jobs(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    register(client, "sensor")
    body = event(
        "sensor",
        {
            "measurements": [{"parameter": "temperature", "value": 1500, "unit": "degC"}],
        },
    )
    first = client.post(f"{BASE}/events", json=body)
    assert first.status_code == 202
    body["metadata"] = {"changed": True}
    conflict = client.post(f"{BASE}/events", json=body)
    assert conflict.status_code == 409
    invalid = client.post(f"{BASE}/events", content=b"{ invalid")
    assert invalid.status_code == 422
    with Session(engine) as session:
        assert len(session.scalars(select(RawEvent)).all()) == 1
        assert len(session.scalars(select(ProcessingJob)).all()) == 1
        assert session.get(RejectedEvent, invalid.json()["rejection_id"]).original == b"{ invalid"
        session.rollback()
        assert process_one(session)
    (value,) = client.get(f"{BASE}/events/{first.json()['raw_id']}/processed").json()[
        "measurements"
    ]
    assert value["value"] == 1500
    assert value["flags"] == ["outside_profile_range"]


def test_failed_commit_keeps_job(api_client: tuple[TestClient, Engine]) -> None:
    from sqlalchemy import event as sqlalchemy_event

    client, engine = api_client
    register(client, "report")
    accepted = client.post(
        f"{BASE}/events",
        json=event("report", {"category": "closure", "message": "Проверка транзакции"}),
    )
    assert accepted.status_code == 202

    def fail(_session: Session) -> None:
        raise RuntimeError("simulated interruption")

    with Session(engine) as session:
        sqlalchemy_event.listen(session, "before_commit", fail, once=True)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            process_one(session)
    assert client.get(f"{BASE}/events").json()[0]["processed"] is False
    with Session(engine) as session:
        assert process_one(session)
        assert not process_one(session)
