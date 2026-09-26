from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.version import ENGINE_VERSION, MODEL_VERSION
from app.db.models import DecisionResultRecord, DecisionRun
from app.decision.schemas.history import RunDetail, RunPage, RunSummary
from app.decision.schemas.models import GroupDecisionRequest, GroupDecisionResult


def save_run(session: Session, request: GroupDecisionRequest, result: GroupDecisionResult) -> str:
    run = DecisionRun(
        request=request.model_dump(mode="json"),
        configuration=request.configuration.model_dump(mode="json"),
        model_version=MODEL_VERSION,
        engine_version=ENGINE_VERSION,
    )
    session.add(run)
    session.flush()
    session.add(DecisionResultRecord(run_id=run.id, result=result.model_dump(mode="json")))
    session.commit()
    return run.id


def get_run(session: Session, run_id: str) -> RunDetail | None:
    row = session.execute(
        select(DecisionRun, DecisionResultRecord)
        .join(DecisionResultRecord, DecisionResultRecord.run_id == DecisionRun.id)
        .where(DecisionRun.id == run_id)
    ).one_or_none()
    if row is None:
        return None
    run, record = row
    return RunDetail(
        id=run.id,
        created_at=run.created_at,
        model_version=run.model_version,
        engine_version=run.engine_version,
        request=GroupDecisionRequest.model_validate(run.request),
        result=GroupDecisionResult.model_validate(record.result),
    )


def list_runs(session: Session, limit: int, offset: int) -> RunPage:
    total = session.scalar(select(func.count()).select_from(DecisionRun)) or 0
    rows = session.execute(
        select(DecisionRun, DecisionResultRecord)
        .join(DecisionResultRecord, DecisionResultRecord.run_id == DecisionRun.id)
        .order_by(DecisionRun.created_at.desc(), DecisionRun.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        RunSummary(
            id=run.id,
            created_at=run.created_at,
            model_version=run.model_version,
            engine_version=run.engine_version,
            expert_count=len(run.request["experts"]),
            alternative_count=len(run.request["alternatives"]),
            leader_id=record.result["ranking"][0],
            integral_consensus=record.result["consensus"]["integral"],
        )
        for run, record in rows
    ]
    return RunPage(items=items, total=total, limit=limit, offset=offset)
