from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.models import DecisionRun
from app.decision import GroupDecisionService
from synthetic_data.runner import SuiteOptions, check_case, generated_cases


def test_generated_suite_api_runs_without_saving_decisions(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    payload = {
        "mode": "generated",
        "count": 8,
        "seed": 41,
        "expert_count": 5,
        "alternative_count": 3,
    }
    generated = client.post("/api/v1/decision/testing/generate", json=payload)
    run = client.post("/api/v1/decision/testing/run", json=payload)
    assert generated.status_code == 200
    assert len(generated.json()) == 8
    assert run.status_code == 200
    assert run.json()["checked"] == 8
    assert run.json()["passed"] == 8
    assert run.json()["failed"] == 0
    assert run.json()["results"][-1]["kind"] == "invalid"
    with Session(engine) as session:
        assert session.scalars(select(DecisionRun)).all() == []


def test_dataset_suite_api_and_bounds(api_client: tuple[TestClient, Engine]) -> None:
    client, _ = api_client
    info = client.get("/api/v1/decision/testing/dataset")
    run = client.post("/api/v1/decision/testing/run", json={"count": 2})
    invalid = client.post("/api/v1/decision/testing/run", json={"count": 51})
    assert info.status_code == 200
    assert info.json()["case_count"] == 300
    assert run.status_code == 200
    assert run.json()["passed"] == 2
    assert invalid.status_code == 422


def test_runner_reports_baseline_regression() -> None:
    record = generated_cases(SuiteOptions(mode="generated", count=1))[0]
    record["baseline"] = {
        "ranking": ["route-99"],
        "scores": {},
        "integral_consensus": 1,
        "group_count": 1,
    }
    outcome = check_case(record, GroupDecisionService())
    assert not outcome.passed
    assert outcome.error == "Ranking differs from baseline"
