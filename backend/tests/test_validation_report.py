from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.decision.schemas.models import (
    Alternative,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustRelation,
)
from app.decision.services.validation import inspect_request


def test_validation_collects_multiple_errors_and_warnings() -> None:
    request = GroupDecisionRequest(
        experts=[Expert(id="a"), Expert(id="b"), Expert(id="b")],
        alternatives=[
            Alternative(id="x", name="X"),
            Alternative(id="y", name="Y", feasible=False),
        ],
        evaluations=[
            ExpertEvaluation(
                expert_id="a",
                alternative_id="x",
                value=FuzzyValue(low=0.5, mode=0.5, high=0.5),
            )
        ],
        trust_relations=[TrustRelation(source_expert_id="a", target_expert_id="a", value=0.5)],
    )
    report = inspect_request(request)
    assert report.valid is False
    assert {issue.code for issue in report.errors} == {
        "duplicate_expert",
        "missing_evaluation",
        "self_trust",
    }
    assert {issue.code for issue in report.warnings} == {
        "isolated_expert",
        "excluded_alternative",
    }


def test_validation_endpoint_reports_logical_errors(api_client: tuple[TestClient, Engine]) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/decision/validate",
        json={
            "experts": [{"id": "a"}, {"id": "b"}],
            "alternatives": [{"id": "x", "name": "X"}],
            "evaluations": [],
        },
    )
    assert response.status_code == 200
    assert response.json()["valid"] is False
    assert len(response.json()["errors"]) == 2
    assert len(response.json()["warnings"]) == 2
