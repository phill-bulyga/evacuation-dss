from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.models import DecisionResultRecord, DecisionRun


def sample_payload() -> dict[str, object]:
    return {
        "experts": [{"id": "e1"}],
        "alternatives": [{"id": "a1", "name": "Route 1"}],
        "evaluations": [
            {
                "expert_id": "e1",
                "alternative_id": "a1",
                "value": {"low": 0.6, "mode": 0.7, "high": 0.8},
            }
        ],
    }


def test_api_evaluation_persistence_and_health(api_client: tuple[TestClient, Engine]) -> None:
    client, engine = api_client
    health = client.get("/health")
    assert health.status_code == 200
    response = client.post("/api/v1/decision/evaluate", json=sample_payload())
    invalid_response = client.post(
        "/api/v1/decision/evaluate",
        json={
            "experts": [{"id": "e1"}],
            "alternatives": [{"id": "a1", "name": "Route 1"}],
            "evaluations": [],
        },
    )
    assert response.status_code == 200
    assert invalid_response.status_code == 422
    assert response.json()["ranking"] == ["a1"]
    run_id = response.headers["X-Decision-Run-Id"]
    with Session(engine) as session:
        run = session.get(DecisionRun, run_id)
        result = session.scalar(
            select(DecisionResultRecord).where(DecisionResultRecord.run_id == run_id)
        )
        assert run is not None
        assert run.request["experts"][0]["id"] == "e1"
        assert result is not None
        assert result.result["ranking"] == ["a1"]
