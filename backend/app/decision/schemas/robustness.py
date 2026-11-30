from app.decision.schemas.models import StrictModel


class LeaderFrequencies(StrictModel):
    cases: int
    changed: int
    leader_counts: dict[str, int]


class ExpertOmission(StrictModel):
    expert_id: str
    leader_id: str


class RobustnessReport(StrictModel):
    run_id: str
    engine_version: str
    saved_leader_id: str
    baseline_leader_id: str
    noise_seed: int
    max_score_shift: float
    noise: LeaderFrequencies
    expert_count: int
    omission: LeaderFrequencies
    omitted_experts: list[ExpertOmission]
