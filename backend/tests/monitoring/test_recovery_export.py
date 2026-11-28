from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.monitoring import EnvironmentState, MonitoringZone
from app.monitoring.fusion import FusionPolicy, Observation, ParameterProfile, build_state
from app.monitoring.preprocessing import normalize
from app.monitoring.recovery import RecoveryPolicy, ScaleProfile
from app.monitoring.schemas import Measurement, parse_event
from app.monitoring.state_store import StateSnapshot
from app.monitoring.time_series import generate_series

START = datetime(2026, 1, 1, tzinfo=UTC)
BASE = "/api/v1/monitoring"


def sample(key: int, when: datetime, value: float | None) -> Observation:
    event = parse_event(
        {
            "source_id": "sensor",
            "event_id": f"e{key}",
            "schema_version": "1.0",
            "event_time": when.isoformat(),
            "modality": "sensor",
            "measurements": [
                {
                    "parameter": "temperature" if value is not None else "smoke",
                    "value": value if value is not None else 10,
                    "unit": "degC" if value is not None else "%",
                }
            ],
        }
    )
    measurement = Measurement.model_validate(event.model_dump()["measurements"][0])
    return Observation(
        key, event, 1, [normalize(measurement)], expected_parameters=("temperature",)
    )


def test_live_recovery_only_uses_earlier_observations_and_keeps_originals() -> None:
    policy = FusionPolicy(
        profiles={
            "temperature": ParameterProfile(
                scale=ScaleProfile(version="fitted-v1", method="min-max", first=0, second=40),
                recovery=RecoveryPolicy(carry_max_age_seconds=10),
            )
        }
    )
    observations = [
        sample(1, START, None),
        sample(2, START + timedelta(seconds=2), 20),
        sample(3, START + timedelta(seconds=2), None),
        sample(4, START + timedelta(seconds=5), None),
        sample(5, START + timedelta(seconds=20), None),
    ]
    state = build_state(observations, START + timedelta(minutes=1), policy)
    assert [(row.raw_id, row.status) for row in state.missing] == [
        (1, "missing"),
        (3, "missing"),
        (4, "carried"),
        (5, "missing"),
    ]
    assert state.missing[2].reference_raw_id == 2
    assert state.missing[2].value == 20
    assert state.missing[2].scaled and state.missing[2].scaled.value == 0.5
    (measured,) = [
        row for row in state.assessments if row.measurement["parameter"] == "temperature"
    ]
    assert measured.scaled and measured.scaled.value == 0.5
    assert state.parameters["temperature"].raw_ids == [2]
    assert state.parameters["temperature"].value == 20


def test_offline_interpolation_and_versioned_z_score() -> None:
    scale = ScaleProfile(version="trained-2", method="z-score", first=10, second=2)
    policy = FusionPolicy(profiles={"temperature": ParameterProfile(scale=scale)})
    end = START + timedelta(minutes=2)
    states = {
        when: (
            key,
            StateSnapshot(
                config=policy,
                content=build_state(
                    [sample(key, when, value)], when + timedelta(minutes=1), policy
                ),
            ),
        )
        for key, when, value in ((11, START, 10), (12, end, 18))
    }
    filled = [
        point
        for point in generate_series(states, "linear", 120, 3)
        if point.parameter == "temperature"
    ]
    assert [point.value for point in filled] == [10, 14, 18]
    assert filled[1].observed is None and filled[1].reference_state_ids == [11, 12]
    assert filled[1].scaled and filled[1].scaled.value == pytest.approx(2)
    short = [
        point
        for point in generate_series(states, "linear", 119, 3)
        if point.parameter == "temperature"
    ]
    assert short[1].status == "missing"
    past = [
        point
        for point in generate_series(states, "carry", 60, 3)
        if point.parameter == "temperature"
    ]
    assert past[1].value == 10 and past[1].reference_state_ids == [11]


def test_series_and_quality_export_scope_and_csv(api_client: tuple[TestClient, Engine]) -> None:
    client, engine = api_client
    configs = FusionPolicy()
    content = build_state([sample(1, START, 22)], START + timedelta(minutes=1), configs)
    snapshot = StateSnapshot(config=configs, content=content)
    zone = "z"
    with Session(engine) as session, session.begin():
        session.add(MonitoringZone(zone_id=zone, definition={}))
        session.flush()
        session.add(
            EnvironmentState(
                zone_id=zone,
                dataset="live",
                window_start=START,
                window_end=START + timedelta(minutes=1),
                policy_id="a" * 64,
                revision=1,
                payload=snapshot.model_dump(mode="json"),
            )
        )
    summary = client.get(f"{BASE}/quality/statistics").json()
    assert summary["zones_sampled"] == 1 and summary["assessments"] == 1
    assert summary["scored"] == 1 and summary["mean_score"] > 0
    query = {"zone_id": zone, "policy_id": "a" * 64}
    exported = client.get(f"{BASE}/states/series/export", params=query).json()
    (temperature,) = [row for row in exported["points"] if row["parameter"] == "temperature"]
    assert temperature["observed"] == 22 and temperature["status"] == "observed"
    csv = client.get(f"{BASE}/states/series/export", params={**query, "format": "csv"})
    assert csv.status_code == 200 and "temperature,degC,22.0,22.0,observed" in csv.text
    assert (
        client.get(
            f"{BASE}/states/series/export",
            params={
                **query,
                "recovery": "linear",
                "max_gap_seconds": 60,
            },
        ).status_code
        == 422
    )
