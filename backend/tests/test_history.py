from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tests.test_api import sample_payload


def test_run_history_replay_and_comparison(api_client: tuple[TestClient, Engine]) -> None:
    client, _ = api_client
    first = client.post("/api/v1/decision/evaluate", json=sample_payload())
    assert first.status_code == 200
    first_id = first.headers["X-Decision-Run-Id"]
    base = "/api/v1/decision/runs"
    page = client.get(f"{base}?limit=1&offset=0")
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["items"][0]["id"] == first_id
    detail = client.get(f"{base}/{first_id}")
    assert detail.status_code == 200
    assert detail.json()["request"]["experts"][0]["id"] == "e1"
    assert detail.json()["engine_version"] == "0.3.0"
    assert client.get(f"{base}/{first_id}/result").json() == first.json()
    explanation = client.get(f"{base}/{first_id}/explanation")
    assert explanation.status_code == 200
    assert explanation.json()["alternatives"][0]["reconstruction_error"] < 1e-12
    sensitivity = client.post(
        f"{base}/{first_id}/sensitivity",
        json={
            "trust_weight_fractions": [0, 0.5],
            "consensus_weight_fractions": [0, 0.3],
        },
    )
    assert sensitivity.status_code == 200
    assert len(sensitivity.json()["cases"]) == 4
    assert sensitivity.json()["leader_stable"] is True
    replay = client.post(f"{base}/{first_id}/replay")
    assert replay.status_code == 200
    assert replay.json()["identical"] is True
    second_id = replay.json()["new_run_id"]
    assert second_id != first_id
    comparison = client.get(f"{base}/{first_id}/compare/{second_id}")
    assert comparison.status_code == 200
    assert comparison.json()["leader_changed"] is False
    assert comparison.json()["alternatives"][0]["score_delta"] == 0
    assert client.get(base).json()["total"] == 2


def test_unknown_run_and_pagination_validation(api_client: tuple[TestClient, Engine]) -> None:
    client, _ = api_client
    assert client.get("/api/v1/decision/runs/missing").status_code == 404
    assert client.post("/api/v1/decision/runs/missing/replay").status_code == 404
    assert client.get("/api/v1/decision/runs?limit=101").status_code == 422
