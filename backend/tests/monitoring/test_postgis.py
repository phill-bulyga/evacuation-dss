import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.monitoring.worker import process_one

BASE = "/api/v1/monitoring"


def test_sqlite_reports_proximity_unavailable(api_client: tuple[TestClient, Engine]) -> None:
    client, _ = api_client
    assert (
        client.get(
            f"{BASE}/events/nearby",
            params={
                "longitude": 0,
                "latitude": 0,
            },
        ).status_code
        == 501
    )


def test_postgis_indexes_membership_and_spheroidal_distance() -> None:
    database = os.environ.get("MONITORING_TEST_POSTGIS_URL")
    if database is None:
        pytest.skip("Start and migrate a disposable PostGIS database for this test")
    os.environ.setdefault("DATABASE_URL", database)
    from app.main import app, get_session

    engine = create_engine(database)

    def database_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = database_session
    prefix = uuid4().hex[:8]
    live, synthetic = f"{prefix}-live", f"{prefix}-test"
    run_dataset = f"synthetic:{prefix}"
    now = datetime.now(UTC)
    common = {
        "event_time": now.isoformat(),
        "modality": "report",
        "schema_version": "1.0",
        "message": "synthetic verification",
        "category": "test",
    }
    try:
        with TestClient(app) as api:
            zone_ids = [f"{prefix}-west", f"{prefix}-east"]
            for zone_id, (left, right) in zip(zone_ids, ((-0.03, 0), (0, 0.03)), strict=True):
                zone = {
                    "zone_id": zone_id,
                    "name": zone_id,
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [left, -0.02],
                                [right, -0.02],
                                [right, 0.02],
                                [left, 0.02],
                                [left, -0.02],
                            ]
                        ],
                    },
                }
                assert api.post(f"{BASE}/zones", json=zone).status_code == 201
            for key, dataset in ((live, None), (synthetic, prefix)):
                response = api.post(
                    f"{BASE}/sources",
                    json={
                        "source_id": key,
                        "name": key,
                        "modality": "report",
                        "synthetic_dataset": dataset,
                        "location": {"type": "Point", "coordinates": [0, 0]},
                    },
                )
                assert response.status_code == 201, response.text

            for key, event_id, longitude in (
                (live, "at-boundary", None),
                (live, "within-2km", 0.01),
                (live, "outside-2km", 0.05),
                (synthetic, "test-at-origin", 0.0),
            ):
                event = {**common, "source_id": key, "event_id": event_id}
                if event_id == "within-2km":
                    # Application metadata is free form. A string is not the synthetic flag.
                    event["metadata"] = {"synthetic": "annotation"}
                if longitude is not None:
                    event["location"] = {"type": "Point", "coordinates": [longitude, 0]}
                admitted = api.post(f"{BASE}/events", json=event)
                assert admitted.status_code == 202, admitted.text
                with Session(engine) as session:
                    assert process_one(session, raw_id=admitted.json()["raw_id"])
                processed = api.get(f"{BASE}/events/{admitted.json()['raw_id']}/processed").json()
                if event_id == "at-boundary":
                    assert {row["zone_id"] for row in processed["windows"]} == set(zone_ids)

            params = {"longitude": 0, "latitude": 0, "radius_m": 2000}
            response = api.get(f"{BASE}/events/nearby", params=params)
            assert response.status_code == 200, response.text
            nearest = response.json()
            assert [item["event_id"] for item in nearest] == ["at-boundary", "within-2km"]
            assert nearest[0]["distance_m"] == 0
            assert nearest[1]["distance_m"] == pytest.approx(1113.1949, abs=0.01)
            assert (
                api.get(
                    f"{BASE}/events/nearby",
                    params={
                        **params,
                        "radius_m": 1000,
                    },
                ).json()
                == nearest[:1]
            )
            (test_result,) = api.get(
                f"{BASE}/events/nearby",
                params={
                    **params,
                    "dataset": run_dataset,
                },
            ).json()
            assert test_result["source_id"] == synthetic
            assert (
                api.get(
                    f"{BASE}/events/nearby",
                    params={
                        **params,
                        "until_time": (now - timedelta(seconds=1)).isoformat(),
                    },
                ).json()
                == []
            )

        with engine.begin() as connection:
            # A very small fixture normally prefers a sequential scan.
            connection.execute(text("SET LOCAL enable_seqscan = off"))
            plans = (
                (
                    """EXPLAIN SELECT zone_id FROM monitoring_zones
                    WHERE ST_Intersects(geometry_wgs84, ST_SetSRID(ST_MakePoint(0, 0), 4326))""",
                    "ix_monitoring_zones_geometry_wgs84",
                ),
                (
                    """EXPLAIN SELECT raw_id FROM monitoring_processed_events
                    WHERE geography_wgs84 IS NOT NULL AND ST_DWithin(
                        geography_wgs84, ST_SetSRID(ST_MakePoint(0, 0), 4326)::geography, 1000
                    )""",
                    "ix_monitoring_processed_geography_wgs84",
                ),
            )
            for query, index in plans:
                plan = "\n".join(connection.scalars(text(query)))
                assert index in plan
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()
