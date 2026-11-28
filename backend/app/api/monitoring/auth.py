import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from app.api.dependencies import SessionDependency
from app.core.settings import settings
from app.db.monitoring import MonitoringSession
from app.monitoring.access import Role, valid_token
from app.monitoring.schemas import Contract
from app.monitoring.synchronization import utc

router = APIRouter(prefix="/api/v1/monitoring/auth", tags=["monitoring-access"])
COOKIE = "evac_monitoring_session"

ROLE_RANK: dict[Role, int] = {"reader": 1, "operator": 2, "admin": 3}


@dataclass(frozen=True)
class Principal:
    user: str
    role: Role


class AccessView(Contract):
    required: bool
    user: str | None = None
    role: Role | None = None


def auth_required() -> bool:
    return settings.monitoring_auth_required or bool(settings.monitoring_auth_users)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def check_origin(connection: HTTPConnection, *, required: bool = False) -> bool:
    origin = connection.headers.get("origin")
    if origin is None:
        return not required
    try:
        parsed = urlsplit(origin)
        return (
            parsed.scheme in {"http", "https"}
            and (not settings.monitoring_secure_cookie or parsed.scheme == "https")
            and parsed.netloc.lower() == connection.headers.get("host", "").lower()
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def token_principal(header: str) -> Principal | None:
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not valid_token(value):
        return None
    supplied = digest(value)
    found = None
    for name, user in settings.monitoring_auth_users.items():
        if hmac.compare_digest(supplied, digest(user.token.get_secret_value())):
            found = Principal(name, user.role)
    return found


def session_principal(session: Session, secret: str | None) -> Principal | None:
    if secret is None or not valid_token(secret):
        return None
    row = session.get(MonitoringSession, digest(secret))
    if row is None or utc(row.expires_at) <= datetime.now(UTC):
        return None
    credential = settings.monitoring_auth_users.get(row.user)
    if credential is None or not hmac.compare_digest(
        row.credential_digest, digest(credential.token.get_secret_value())
    ):
        return None
    return Principal(row.user, credential.role)


def principal_for(connection: HTTPConnection, session: Session) -> Principal | None:
    if not auth_required():
        return Principal("local", "admin")
    header = connection.headers.get("authorization")
    if header is not None:
        return token_principal(header)
    return session_principal(session, connection.cookies.get(COOKIE))


def unauthorized() -> HTTPException:
    return HTTPException(401, "Требуется вход в мониторинг", headers={"WWW-Authenticate": "Bearer"})


def require_read(request: Request, session: SessionDependency) -> Principal:
    cookie_write = (
        auth_required() and "authorization" not in request.headers and COOKIE in request.cookies
    )
    if request.method not in {"GET", "HEAD", "OPTIONS"} and not check_origin(
        request, required=cookie_write
    ):
        raise HTTPException(403, "Недопустимый источник запроса")
    with session.begin():
        principal = principal_for(request, session)
    if principal is None:
        raise unauthorized()
    return principal


AccessDependency = Annotated[Principal, Depends(require_read)]


def require_operator(principal: AccessDependency) -> None:
    if ROLE_RANK[principal.role] < ROLE_RANK["operator"]:
        raise HTTPException(403, "Требуется роль оператора")


def require_admin(principal: AccessDependency) -> None:
    if principal.role != "admin":
        raise HTTPException(403, "Требуется роль администратора")


@router.get("/session")
def status(request: Request, response: Response, session: SessionDependency) -> AccessView:
    response.headers["Cache-Control"] = "no-store"
    principal = principal_for(request, session)
    return AccessView(
        required=auth_required(),
        user=principal.user if principal else None,
        role=principal.role if principal else None,
    )


@router.post("/session")
def sign_in(request: Request, response: Response, session: SessionDependency) -> AccessView:
    if not check_origin(request):
        raise HTTPException(403, "Недопустимый источник запроса")
    if not auth_required():
        return status(request, response, session)
    principal = token_principal(request.headers.get("authorization", ""))
    if principal is None:
        raise unauthorized()
    now = datetime.now(UTC)
    prior = request.cookies.get(COOKIE)
    if prior and valid_token(prior):
        session.execute(delete(MonitoringSession).where(MonitoringSession.digest == digest(prior)))
    session.execute(delete(MonitoringSession).where(MonitoringSession.expires_at <= now))
    secret = secrets.token_urlsafe(32)
    credential = settings.monitoring_auth_users[principal.user]
    session.add(
        MonitoringSession(
            digest=digest(secret),
            user=principal.user,
            credential_digest=digest(credential.token.get_secret_value()),
            expires_at=now + timedelta(seconds=settings.monitoring_session_seconds),
        )
    )
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        COOKIE,
        secret,
        httponly=True,
        samesite="strict",
        secure=settings.monitoring_secure_cookie,
        max_age=settings.monitoring_session_seconds,
        path="/",
    )
    return AccessView(required=True, user=principal.user, role=principal.role)


@router.delete("/session", status_code=204)
def sign_out(request: Request, response: Response, session: SessionDependency) -> None:
    secret = request.cookies.get(COOKIE)
    if not check_origin(request, required=auth_required() and secret is not None):
        raise HTTPException(403, "Недопустимый источник запроса")
    if secret and valid_token(secret):
        session.execute(delete(MonitoringSession).where(MonitoringSession.digest == digest(secret)))
        session.commit()
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(
        COOKIE, httponly=True, samesite="strict", secure=settings.monitoring_secure_cookie, path="/"
    )
