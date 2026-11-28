from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.db.monitoring import MonitoringSession
from app.monitoring.access import Credential

BASE = "/api/v1/monitoring"
LOGIN = f"{BASE}/auth/session"
ORIGIN = {"Origin": "http://testserver"}
READER = "r" * 64
OPERATOR = "o" * 64
ADMIN = "a" * 64


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def configure(monkeypatch: pytest.MonkeyPatch) -> dict[str, Credential]:
    from app.core.settings import settings

    users = {
        "reviewer": Credential(role="reader", token=SecretStr(READER)),
        "analyst": Credential(role="operator", token=SecretStr(OPERATOR)),
        "maintainer": Credential(role="admin", token=SecretStr(ADMIN)),
    }
    monkeypatch.setattr(settings, "monitoring_auth_required", True)
    monkeypatch.setattr(settings, "monitoring_auth_users", users)
    return users


def test_permissions_and_legacy_module(
    api_client: tuple[TestClient, Engine],
    configure: dict[str, Credential],
) -> None:
    client, _ = api_client
    source = {"source_id": "sensor", "name": "Sensor", "modality": "sensor"}
    assert client.get(f"{BASE}/sources").status_code == 401
    assert client.get(f"{BASE}/statistics", headers=bearer("x" * 32)).status_code == 401
    assert client.get(f"{BASE}/sources", headers=bearer(READER)).status_code == 200
    assert client.post(f"{BASE}/sources", headers=bearer(READER), json=source).status_code == 403
    assert client.post(f"{BASE}/sources", headers=bearer(OPERATOR), json=source).status_code == 403
    assert client.post(f"{BASE}/sources", headers=bearer(ADMIN), json=source).status_code == 201
    assert (
        client.patch(
            f"{BASE}/sources/sensor", headers=bearer(OPERATOR), json={"name": "Edited"}
        ).status_code
        == 403
    )
    assert (
        client.post(f"{BASE}/scenarios", headers=bearer(READER), json={"kind": "fire"}).status_code
        == 403
    )
    assert (
        client.post(
            f"{BASE}/scenarios", headers=bearer(OPERATOR), json={"kind": "fire"}
        ).status_code
        == 201
    )
    assert client.get("/api/v1/decision/runs").status_code == 200
    assert client.get("/health").status_code == 200


def test_session_origin_cookie_and_revocation(
    api_client: tuple[TestClient, Engine],
    configure: dict[str, Credential],
) -> None:
    from app.api.monitoring.auth import COOKIE

    client, engine = api_client
    assert client.get(LOGIN).json() == {"required": True, "user": None, "role": None}
    assert (
        client.post(
            LOGIN, headers={**bearer(OPERATOR), "Origin": "http://other.invalid"}
        ).status_code
        == 403
    )
    login = client.post(LOGIN, headers={**bearer(OPERATOR), **ORIGIN})
    assert login.json()["role"] == "operator"
    cookie = login.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    value = client.cookies.get(COOKIE)
    assert value
    with Session(engine) as session:
        stored = session.scalars(select(MonitoringSession)).one()
        assert value not in (stored.digest, stored.credential_digest)
        assert OPERATOR not in (stored.digest, stored.credential_digest)
    assert client.get(f"{BASE}/events").status_code == 200
    assert client.post(f"{BASE}/scenarios", json={"kind": "fire"}).status_code == 403
    assert (
        client.post(f"{BASE}/scenarios", json={"kind": "fire"}, headers=ORIGIN).status_code == 201
    )
    assert client.post(f"{BASE}/events/batch", headers=ORIGIN, json=[]).status_code == 201
    assert client.delete(LOGIN, headers={"Origin": "http://other.invalid"}).status_code == 403
    assert client.delete(LOGIN, headers=ORIGIN).status_code == 204
    assert client.get(f"{BASE}/events", headers={"Cookie": f"{COOKIE}={value}"}).status_code == 401


def test_session_expires_or_is_revoked_on_token_rotation(
    api_client: tuple[TestClient, Engine],
    configure: dict[str, Credential],
) -> None:
    client, engine = api_client
    client.post(LOGIN, headers={**bearer(READER), **ORIGIN}).raise_for_status()
    with Session(engine) as session, session.begin():
        stored = session.scalars(select(MonitoringSession)).one()
        stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert client.get(f"{BASE}/events").status_code == 401
    client.post(LOGIN, headers={**bearer(READER), **ORIGIN}).raise_for_status()
    configure["reviewer"] = Credential(role="reader", token=SecretStr("n" * 64))
    assert client.get(f"{BASE}/events").status_code == 401
    assert client.get(f"{BASE}/events", headers=bearer("n" * 64)).status_code == 200


def test_websocket_requires_access_and_closes_after_logout(
    api_client: tuple[TestClient, Engine],
    configure: dict[str, Credential],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.monitoring import live

    client, engine = api_client
    monkeypatch.setattr(live, "SessionLocal", lambda: Session(engine))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/monitoring", headers=ORIGIN):
            pytest.fail("Unauthenticated WebSocket")
    client.post(LOGIN, headers={**bearer(READER), **ORIGIN}).raise_for_status()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/monitoring", headers={"Origin": "http://third.invalid"}):
            pytest.fail("Cross-origin WebSocket")
    with client.websocket_connect("/ws/monitoring", headers=ORIGIN) as socket:
        assert socket.receive_json()["type"] == "refresh"
        assert client.delete(LOGIN, headers=ORIGIN).status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008


def test_required_mode_without_credentials_is_closed(
    api_client: tuple[TestClient, Engine],
    configure: dict[str, Credential],
) -> None:
    client, _ = api_client
    configure.clear()
    assert client.get(LOGIN).json()["required"]
    assert client.get(f"{BASE}/events").status_code == 401
    assert client.post(LOGIN, headers=bearer(ADMIN)).status_code == 401
