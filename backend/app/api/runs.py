from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.dependencies import ServiceDependency, SessionDependency
from app.db.repository import get_run, list_runs, save_run
from app.decision.domain.exceptions import ValidationError
from app.decision.schemas.explanation import DecisionExplanation
from app.decision.schemas.history import ReplayResult, RunComparison, RunDetail, RunPage
from app.decision.schemas.models import GroupDecisionResult
from app.decision.schemas.robustness import RobustnessReport
from app.decision.schemas.sensitivity import SensitivityReport, SensitivityRequest
from app.decision.services.comparison import compare_results
from app.decision.services.explanation import explain_decision
from app.decision.services.robustness import analyze_robustness
from app.decision.services.sensitivity import analyze_sensitivity

router = APIRouter(prefix="/api/v1/decision/runs", tags=["decision runs"])


def run_or_404(session: SessionDependency, run_id: str) -> RunDetail:
    run = get_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Decision run not found")
    return run


@router.get("", response_model=RunPage)
def get_runs(
    session: SessionDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> RunPage:
    return list_runs(session, limit, offset)


@router.get("/{run_id}", response_model=RunDetail)
def get_run_detail(run_id: str, session: SessionDependency) -> RunDetail:
    return run_or_404(session, run_id)


@router.get("/{run_id}/result", response_model=GroupDecisionResult)
def get_run_result(run_id: str, session: SessionDependency) -> GroupDecisionResult:
    return run_or_404(session, run_id).result


@router.get("/{run_id}/explanation", response_model=DecisionExplanation)
def get_run_explanation(run_id: str, session: SessionDependency) -> DecisionExplanation:
    run = run_or_404(session, run_id)
    return explain_decision(run.id, run.request, run.result)


@router.post("/{run_id}/sensitivity", response_model=SensitivityReport)
def get_run_sensitivity(
    run_id: str,
    grid: SensitivityRequest,
    session: SessionDependency,
    service: ServiceDependency,
) -> SensitivityReport:
    run = run_or_404(session, run_id)
    return analyze_sensitivity(run, grid, service)


@router.post("/{run_id}/robustness", response_model=RobustnessReport)
def get_run_robustness(
    run_id: str, session: SessionDependency, service: ServiceDependency
) -> RobustnessReport:
    run = run_or_404(session, run_id)
    try:
        return analyze_robustness(run, service)
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{run_id}/replay", response_model=ReplayResult)
def replay_run(run_id: str, session: SessionDependency, service: ServiceDependency) -> ReplayResult:
    source = run_or_404(session, run_id)
    result = service.evaluate(source.request)
    new_run_id = save_run(session, source.request, result)
    return ReplayResult(
        source_run_id=run_id,
        new_run_id=new_run_id,
        result=result,
        comparison=compare_results(run_id, source.result, new_run_id, result),
        identical=source.result == result,
    )


@router.get("/{run_id}/compare/{other_run_id}", response_model=RunComparison)
def compare_runs(run_id: str, other_run_id: str, session: SessionDependency) -> RunComparison:
    old = run_or_404(session, run_id)
    new = run_or_404(session, other_run_id)
    return compare_results(old.id, old.result, new.id, new.result)
