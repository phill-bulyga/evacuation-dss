from fastapi import FastAPI, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import ServiceDependency, SessionDependency, get_session
from app.api.runs import router as runs_router
from app.api.testing import router as testing_router
from app.api.validation import router as validation_router
from app.core.version import ENGINE_VERSION
from app.db.repository import save_run
from app.decision.domain.exceptions import DecisionError, ValidationError
from app.decision.schemas import GroupDecisionRequest, GroupDecisionResult

app = FastAPI(title="Group Decision Module", version=ENGINE_VERSION)
app.include_router(runs_router)
app.include_router(validation_router)
app.include_router(testing_router)
__all__ = ["app", "get_session"]


@app.get("/health")
def health(session: SessionDependency) -> dict[str, str]:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok", "database": "ok"}


@app.post("/api/v1/decision/evaluate", response_model=GroupDecisionResult)
def evaluate(
    request: GroupDecisionRequest,
    response: Response,
    session: SessionDependency,
    service: ServiceDependency,
) -> GroupDecisionResult:
    try:
        result = service.evaluate(request)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DecisionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    run_id = save_run(session, request, result)
    response.headers["X-Decision-Run-Id"] = run_id
    return result
