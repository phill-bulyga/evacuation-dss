from fastapi.testclient import TestClient
from sqlalchemy import Engine

BASE = "/api/v1/decision"


def test_saved_decision_robustness_recomputes_without_each_expert(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, _ = api_client
    response = client.post(
        f"{BASE}/evaluate",
        json={
            "experts": [{"id": "e1"}, {"id": "e2"}],
            "alternatives": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
            "evaluations": [
                {
                    "expert_id": expert,
                    "alternative_id": alternative,
                    "value": {"low": score, "mode": score, "high": score},
                }
                for expert, alternative, score in [
                    ("e1", "a", 0.9),
                    ("e1", "b", 0.1),
                    ("e2", "a", 0.4),
                    ("e2", "b", 0.6),
                ]
            ],
            "trust_relations": [{"source_expert_id": "e1", "target_expert_id": "e2", "value": 0.4}],
        },
    )
    assert response.status_code == 200, response.text
    run_id = response.headers["X-Decision-Run-Id"]
    path = f"{BASE}/runs/{run_id}/robustness"
    check = client.post(path)
    assert check.status_code == 200, check.text
    report = check.json()
    assert report == client.post(path).json()
    assert report["baseline_leader_id"] == report["saved_leader_id"] == "a"
    assert report["noise"] == {"cases": 24, "changed": 0, "leader_counts": {"a": 24}}
    assert report["omission"] == {"cases": 2, "changed": 1, "leader_counts": {"a": 1, "b": 1}}
    assert report["omitted_experts"] == [
        {"expert_id": "e1", "leader_id": "b"},
        {"expert_id": "e2", "leader_id": "a"},
    ]
    assert client.get(f"{BASE}/runs").json()["total"] == 1
    assert client.get(f"{BASE}/runs/{run_id}/result").json() == response.json()
