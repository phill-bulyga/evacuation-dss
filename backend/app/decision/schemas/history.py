from datetime import datetime

from app.decision.schemas.models import GroupDecisionRequest, GroupDecisionResult, StrictModel


class RunSummary(StrictModel):
    id: str
    created_at: datetime
    model_version: str
    engine_version: str
    expert_count: int
    alternative_count: int
    leader_id: str
    integral_consensus: float


class RunPage(StrictModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int


class RunDetail(StrictModel):
    id: str
    created_at: datetime
    model_version: str
    engine_version: str
    request: GroupDecisionRequest
    result: GroupDecisionResult


class AlternativeChange(StrictModel):
    alternative_id: str
    old_rank: int | None
    new_rank: int | None
    old_score: float | None
    new_score: float | None
    score_delta: float | None


class RunComparison(StrictModel):
    old_run_id: str
    new_run_id: str
    leader_changed: bool
    old_leader_id: str
    new_leader_id: str
    consensus_delta: float
    alternatives: list[AlternativeChange]


class ReplayResult(StrictModel):
    source_run_id: str
    new_run_id: str
    result: GroupDecisionResult
    comparison: RunComparison
    identical: bool
