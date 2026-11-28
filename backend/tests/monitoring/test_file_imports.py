import csv
import io
import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.monitoring import MonitoringImport, RawEvent, RejectedEvent

BASE = "/api/v1/monitoring"


def event(event_id: str) -> dict[str, Any]:
    return {
        "source_id": "sensor",
        "event_id": event_id,
        "event_time": "2026-01-01T00:00:00Z",
        "schema_version": "1.0",
        "modality": "sensor",
        "measurements": [{"parameter": "temperature", "unit": "degC", "value": 12}],
    }


def register(client: TestClient, modality: str) -> None:
    assert (
        client.post(
            f"{BASE}/sources",
            json={
                "source_id": modality,
                "name": modality,
                "modality": modality,
            },
        ).status_code
        == 201
    )


def test_json_batch_links_original_and_retains_valid_and_rejected_rows(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = api_client
    register(client, "sensor")
    content = json.dumps([event("a"), {"event_id": "broken"}, event("a")], indent=2).encode()
    response = client.post(f"{BASE}/events/batch", content=content)
    assert response.status_code == 201
    result = response.json()
    assert [row["status"] for row in result["items"]] == ["accepted", "rejected", "duplicate"]
    with Session(engine) as session:
        assert session.get_one(MonitoringImport, result["import_id"]).original == content
        raw = session.scalars(select(RawEvent)).one()
        assert raw.import_id == result["import_id"] and json.loads(raw.original) == event("a")
        assert session.scalars(select(RejectedEvent)).one().import_id == result["import_id"]


def test_csv_and_geojson_uses_common_event_validation(
    api_client: tuple[TestClient, Engine],
) -> None:
    client, _ = api_client
    register(client, "sensor")
    register(client, "geospatial")
    buffer = io.StringIO()
    item = event("csv")
    writer = csv.DictWriter(buffer, fieldnames=list(item))
    writer.writeheader()
    writer.writerow({**item, "measurements": json.dumps(item["measurements"])})
    writer.writerow({**item, "measurements": "{invalid"})
    csv_response = client.post(f"{BASE}/imports?format=csv", content=buffer.getvalue().encode())
    assert [i["status"] for i in csv_response.json()["items"]] == ["accepted", "rejected"]
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [39, 47]},
                "properties": {
                    "source_id": "geospatial",
                    "event_id": "geo",
                    "event_time": "2026-01-01T00:00:00Z",
                    "schema_version": "1.0",
                    "category": "bridge",
                    "object_id": "bridge-1",
                },
            }
        ],
    }
    geo_response = client.post(f"{BASE}/imports?format=geojson", json=geo)
    assert geo_response.status_code == 201
    body = geo_response.json()
    assert body["items"][0]["status"] == "accepted"
    (read,) = client.get(f"{BASE}/events", params={"import_id": body["import_id"]}).json()
    assert read["event"]["location"]["coordinates"] == [39, 47]
