from fastapi.testclient import TestClient
from sqlalchemy import Engine

BASE = "/api/v1/monitoring"


def test_water_replay_changes_only_when_evidence_has_arrived(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, _ = api_client
    cases = {}
    for kind in ("rise", "spike"):
        response = client.get(f"{BASE}/scenarios/water-replay", params={"kind": kind})
        assert response.status_code == 200, response.text
        cases[kind] = response.json()["frames"]

    rise, spike = cases["rise"], cases["spike"]
    assert rise[:3] == spike[:3]
    assert rise[2]["elapsed_seconds"] == 120
    assert rise[2]["assessment"]["value_m"] == 2.5
    assert rise[2]["assessment"]["status"] == "unconfirmed_high"
    assert rise[3]["assessment"]["status"] == "unconfirmed_high"
    assert rise[4]["elapsed_seconds"] == 185
    peer = rise[4]["received"][0]
    assert peer["observed_seconds"] == 130
    assert peer["received_seconds"] == 185
    assert rise[4]["assessment"]["status"] == "corroborated_high"
    assert rise[4]["assessment"]["evidence_raw_ids"] == [peer["id"]]
    assert spike[-2]["assessment"]["status"] == "unconfirmed_high"
    assert spike[-1]["assessment"]["status"] == "isolated_possible_fault"
    assert spike[-1]["assessment"]["value_m"] == 2.5
    assert client.get(f"{BASE}/events").json() == []
