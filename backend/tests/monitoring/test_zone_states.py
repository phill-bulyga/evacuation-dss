from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.monitoring import RawEvent
from app.monitoring.fusion import FusionPolicy, QualityWeights
from app.monitoring.synchronization import WindowPolicy, window_starts
from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"
START = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
CENTER = {"type": "Point", "coordinates": [39, 47]}
BOUNDARY = {"type": "Point", "coordinates": [38, 47]}
RING = [[38, 46], [40, 46], [40, 48], [38, 48], [38, 46]]
WEIGHTS = QualityWeights(reliability=1, completeness=0, freshness=0, validity=0, consistency=0)
POLICY = FusionPolicy(weights=WEIGHTS)


def create_zone(client: TestClient, zone_id: str = "area", ring: Any = RING) -> int:
    return client.post(
        f"{BASE}/zones",
        json={
            "zone_id": zone_id,
            "name": zone_id,
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        },
    ).status_code


def create_source(
    client: TestClient,
    source_id: str,
    dataset: str | None = None,
    *,
    reliability: float = 1,
    location: dict[str, Any] | None = None,
) -> None:
    response = client.post(
        f"{BASE}/sources",
        json={
            "source_id": source_id,
            "name": source_id,
            "modality": "sensor",
            "synthetic_dataset": dataset,
            "reliability": reliability,
            "location": location,
            "expected_parameters": ["temperature", "smoke"],
        },
    )
    assert response.status_code == 201, response.text


def submit(
    client: TestClient,
    engine: Engine,
    source: str,
    event_id: str,
    value: float,
    *,
    offset: int = 10,
    received: int = 20,
    location: dict[str, Any] | None = CENTER,
    policy: FusionPolicy = POLICY,
) -> int:
    response = client.post(
        f"{BASE}/events",
        json={
            "source_id": source,
            "event_id": event_id,
            "schema_version": "1.0",
            "modality": "sensor",
            "event_time": (START + timedelta(seconds=offset)).isoformat(),
            "location": location,
            "measurements": [{"parameter": "temperature", "value": value, "unit": "degC"}],
        },
    )
    assert response.status_code == 202, response.text
    raw_id = response.json()["raw_id"]
    with Session(engine) as session, session.begin():
        session.get_one(RawEvent, raw_id).received_at = START + timedelta(seconds=received)
    with Session(engine) as session:
        assert process_one(session, policy)
    return raw_id


def temperature(state: dict[str, Any]) -> dict[str, Any]:
    return state["snapshot"]["content"]["parameters"]["temperature"]


def test_half_open_sliding_windows_at_boundaries() -> None:
    policy = WindowPolicy(duration_seconds=60, step_seconds=30, lateness_seconds=10)
    assert window_starts(START, policy) == [START - timedelta(seconds=30), START]
    assert window_starts(START + timedelta(seconds=60), policy) == [
        START + timedelta(seconds=30),
        START + timedelta(seconds=60),
    ]
    with pytest.raises(ValueError, match="must not exceed"):
        WindowPolicy(duration_seconds=30, step_seconds=60)


def test_revisions_provenance_and_frequency_neutral_weighting(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    assert create_zone(client) == 201
    assert create_zone(client, "overlap") == 201
    create_source(client, "fast", "trial", location=BOUNDARY)
    create_source(client, "slow", "trial")
    first = submit(client, engine, "fast", "later", 10, offset=15, location=None)
    second = submit(client, engine, "fast", "early", 10, offset=5, received=70, location=None)
    third = submit(client, engine, "slow", "spike", 100, received=90)
    states = client.get(f"{BASE}/states", params={"zone_id": "area"}).json()
    assert [item["revision"] for item in states] == [3, 2, 1]
    assert temperature(states[0])["value"] == pytest.approx(55)
    assert temperature(states[0])["maximum"] == 100
    assert temperature(states[1])["value"] == 10
    assert temperature(states[0])["raw_ids"] == [second, third, first]
    quality = states[0]["snapshot"]["content"]["assessments"][0]["quality"]
    assert quality["completeness"] == 0.5
    assert quality["available"]["consistency"] is False
    assert client.get(f"{BASE}/states/{states[0]['id']}/provenance").json()["events"] == [
        second,
        third,
        first,
    ]
    assert client.get(f"{BASE}/states/latest").json() == []
    latest = client.get(f"{BASE}/states/latest", params={"dataset": "synthetic:trial"}).json()
    assert [(item["zone_id"], item["revision"]) for item in latest] == [("area", 3), ("overlap", 3)]


def test_closed_window_preserves_event_without_revising_state(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    assert create_zone(client) == 201
    create_source(client, "source")
    first = submit(client, engine, "source", "eligible", 23, received=179)
    late = submit(client, engine, "source", "too-late", 60, received=180)
    unknown = submit(client, engine, "source", "no-location", 23, location=None)
    states = client.get(f"{BASE}/states").json()
    assert len(states) == 1
    assert states[0]["closed"] is True
    assert temperature(states[0])["raw_ids"] == [first]
    late_windows = client.get(f"{BASE}/events/{late}/processed").json()["windows"]
    assert late_windows == [
        {
            "zone_id": "area",
            "window_start": START.isoformat().replace("+00:00", "Z"),
            "state_revision": None,
        }
    ]
    assert client.get(f"{BASE}/events/{unknown}/processed").json()["windows"] == []


def test_zero_weight_and_spatial_quality(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    bowtie = [[38, 46], [40, 48], [38, 48], [40, 46], [38, 46]]
    assert create_zone(client, "invalid", bowtie) == 422
    assert create_zone(client) == 201
    create_source(client, "r1", "zero", reliability=0)
    create_source(client, "r2", "zero", reliability=0)
    submit(client, engine, "r1", "e", 1)
    submit(client, engine, "r2", "e", 100)
    (latest,) = client.get(f"{BASE}/states/latest", params={"dataset": "synthetic:zero"}).json()
    data = temperature(latest)
    assert data["value"] is None and not data["available"]
    assert data["minimum"] == 1 and data["maximum"] == 100
    quality = latest["snapshot"]["content"]["assessments"][0]["quality"]
    assert quality["available"]["consistency"] is True
    assert quality["consistency"] < 0.001
    assert "disagreement" in quality["flags"]
    assert quality["score"] == 0


def test_late_observation_recomputes_causal_features_without_hiding_spike(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    assert create_zone(client) == 201
    create_source(client, "s", "causal")
    spike = submit(client, engine, "s", "spike", 100, offset=50, received=55)
    for offset in (10, 20, 30, 40):
        submit(
            client, engine, "s", f"baseline-{offset}", 20 + offset / 10, offset=offset, received=65
        )
    states = client.get(f"{BASE}/states", params={"dataset": "synthetic:causal"}).json()
    current = states[0]["snapshot"]["content"]["assessments"]
    (original,) = states[-1]["snapshot"]["content"]["assessments"]
    assert original["features"]["samples"] == 0
    assert current[0]["features"]["samples"] == 0
    assert current[-1]["raw_id"] == spike and current[-1]["features"]["samples"] == 4
    assert current[-1]["features"]["median"] == pytest.approx(22.5)
    assert "mad_outlier" in current[-1]["quality"]["flags"]
    assert "iqr_outlier" in current[-1]["quality"]["flags"]
    assert temperature(states[0])["maximum"] == 100
