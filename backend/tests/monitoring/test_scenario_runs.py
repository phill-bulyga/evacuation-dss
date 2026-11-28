from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.db.monitoring import ScenarioRun
from app.monitoring.scenario_jobs import advance
from app.monitoring.scenarios import ScenarioConfig, generate, manifest
from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"


@pytest.mark.parametrize(
    ("kind", "parameter"),
    [
        ("fire", "smoke"),
        ("flood", "water_level"),
        ("industrial", "gas_concentration"),
        ("normal", "temperature"),
    ],
)
def test_deterministic_plans(kind: Any, parameter: str) -> None:
    config = ScenarioConfig(kind=kind, seed=123, duration_seconds=10, sensor_count=2)
    plan = generate(config)
    assert manifest(plan) == manifest(generate(config))
    assert manifest(plan) != manifest(generate(config.model_copy(update={"seed": 124})))
    assert parameter in plan.truth[0].measurements
    assert {entry.payload["modality"] for entry in plan.events} == {
        "sensor",
        "geospatial",
        "telemetry",
        "report",
    }
    assert ("outage" in {flag for row in plan.truth for flag in row.flags}) == (kind == "normal")


def start(client: TestClient, scenario_id: str, mode: str = "accelerated") -> dict[str, Any]:
    response = client.post(f"{BASE}/scenarios/{scenario_id}/runs", json={"mode": mode})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "scheduled"
    return response.json()


def scenario(client: TestClient, **config: Any) -> str:
    response = client.post(
        f"{BASE}/scenarios",
        json={
            "kind": "fire",
            "seed": 77,
            "duration_seconds": 3,
            "sensor_count": 2,
            **config,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_runs_share_truth_and_results_but_are_isolated(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    scenario_id = scenario(client, duplicates=1, outliers=1, max_delay_seconds=2)
    runs = [start(client, scenario_id) for _ in range(2)]
    assert runs[0]["manifest"] == runs[1]["manifest"]
    now = datetime.now(UTC) + timedelta(seconds=2)
    with Session(engine) as session:
        for _ in range(sum(run["manifest"]["event_count"] for run in runs) + 1):
            generated = advance(session, now)
            processed = process_one(session)
            if not generated and not processed:
                break
        else:
            pytest.fail("Run did not drain")
    histories = []
    for run in runs:
        run_id = run["id"]
        detail = client.get(f"{BASE}/scenario-runs/{run_id}").json()
        assert detail["status"] == "completed"
        assert detail["accepted"] == detail["processed"] == 9
        assert detail["duplicates"] == 6 and detail["rejected"] == 0
        truth = client.get(f"{BASE}/scenario-runs/{run_id}/truth").json()
        assert len(truth) == 6 and "outlier" in truth[0]["flags"]
        events = client.get(f"{BASE}/events", params={"run_id": run_id}).json()
        assert len(events) == 9
        assert all(row["run_id"] == run_id and row["logical_received_at"] for row in events)
        (state,) = client.get(f"{BASE}/states/latest", params={"dataset": run["dataset"]}).json()
        assert state["zone_id"] == f"{run_id}:zone"
        assert len(state["snapshot"]["content"]["events"]) == 9
        temperatures = state["snapshot"]["content"]["parameters"]["temperature"]
        histories.append((truth, temperatures["value"], temperatures["maximum"]))
        stolen = client.post(f"{BASE}/events", json=events[0]["event"])
        assert stolen.status_code == 422
    assert client.get(f"{BASE}/states/latest").json() == []
    assert histories[0] == histories[1]


def test_real_time_dispatch_and_stop(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    run = start(client, scenario(client, duration_seconds=20, max_delay_seconds=0), "realtime")
    run_id = run["id"]
    start_time = datetime.fromisoformat(run["started_at"])
    with Session(engine) as session:
        assert not advance(session, start_time - timedelta(microseconds=1))
        assert advance(session, start_time)
        assert advance(session, start_time)
        assert not advance(session, start_time)
    stopped = client.post(f"{BASE}/scenario-runs/{run_id}/stop").json()
    assert stopped["status"] == "stopped" and stopped["dispatched"] == 2
    with Session(engine) as session:
        assert not advance(session, start_time + timedelta(minutes=1))
        assert process_one(session)
        assert process_one(session)
        assert not process_one(session)
        session.begin()
        persisted = session.get_one(ScenarioRun, run_id)
        assert persisted.status == "stopped" and persisted.cursor == 2
