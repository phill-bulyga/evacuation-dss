from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.monitoring.water_level import WaterStation
from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"
START = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("followup", "status"),
    [
        ([("a", 180, 100), ("a", 240, 102)], "isolated_possible_fault"),
        ([("a", 180, 251), ("a", 240, 255)], "persistent_single_source"),
        ([("b", 130, 248)], "corroborated_high"),
        ([("mirror", 130, 248)], "unconfirmed_high"),
        ([("synthetic", 130, 248)], "unconfirmed_high"),
        ([("b", 130, 100), ("c", 130, 248)], "conflicting_readings"),
        ([("a", 120, 100), ("b", 130, 248)], "ambiguous_timestamp"),
        ([("b", 130, 248), ("b", 130, 100)], "unconfirmed_high"),
        ([("a", 240, 100), ("a", 300, 101)], "unconfirmed_high"),
        ([("b", 140, 248)], "unconfirmed_high"),
        ([("b", 130, 1200)], "unconfirmed_high"),
    ],
)
def test_water_review_updates_from_processed_evidence(
    api_client: tuple[TestClient, Engine],
    monkeypatch: pytest.MonkeyPatch,
    followup: list[tuple[str, int, float]],
    status: str,
) -> None:
    from app.core.settings import settings

    client, engine = api_client
    sources = {
        "a": "sensor-a",
        "b": "sensor-b",
        "c": "sensor-c",
        "mirror": "sensor-a",
        "synthetic": "sensor-c",
    }
    station = WaterStation(
        sources=sources,
        high_m=2,
        minimum_m=0,
        maximum_m=10,
        agreement_m=0.15,
        jump_m=0.5,
        max_gap_seconds=90,
        peer_skew_seconds=15,
    )
    monkeypatch.setattr(settings, "monitoring_water_stations", {"test": station})
    for source in sources:
        definition = {"source_id": source, "name": source, "modality": "sensor"}
        if source == "synthetic":
            definition["synthetic_dataset"] = "demo"
        assert client.post(f"{BASE}/sources", json=definition).status_code == 201

    def feed(source: str, offset: int, value: float, sequence: int) -> int:
        response = client.post(
            f"{BASE}/events",
            json={
                "source_id": source,
                "event_id": f"sample-{sequence}",
                "event_time": (START + timedelta(seconds=offset)).isoformat(),
                "schema_version": "1.0",
                "modality": "sensor",
                "measurements": [{"parameter": "water_level", "value": value, "unit": "cm"}],
            },
        )
        assert response.status_code == 202, response.text
        raw_id = int(response.json()["raw_id"])
        with Session(engine) as session:
            assert process_one(session, raw_id=raw_id)
        return raw_id

    initial_id = feed("a", 0, 100, 0)
    baseline_id = feed("a", 60, 100, 1)
    peak_id = feed("a", 120, 250, 2)
    path = f"{BASE}/events/{peak_id}/processed"
    assert client.get(path).json()["water_assessment"]["status"] == "unconfirmed_high"
    assert client.get(f"{BASE}/events/{initial_id}/processed").json()["water_assessment"] is None

    later_ids = [feed(*sample, sequence=sequence) for sequence, sample in enumerate(followup, 3)]
    processed = client.get(path).json()
    assert processed["measurements"][0]["original_value"] == 250
    assert processed["measurements"][0]["value"] == 2.5
    assessment = processed["water_assessment"]
    assert assessment["status"] == status
    assert assessment["value_m"] == 2.5
    if status == "isolated_possible_fault":
        assert assessment["evidence_raw_ids"] == [baseline_id, *later_ids]
    elif status in {"corroborated_high", "conflicting_readings", "persistent_single_source"}:
        assert assessment["evidence_raw_ids"] == later_ids

    outside_id = feed("a", 360, 1200, 10)
    outside = client.get(f"{BASE}/events/{outside_id}/processed").json()["water_assessment"]
    assert outside["status"] == "outside_range"
    assert outside["value_m"] == 12
