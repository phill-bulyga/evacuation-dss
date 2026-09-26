from app.decision.schemas.models import FuzzyValue, StrictModel


class ExpertContribution(StrictModel):
    expert_id: str
    group_id: str
    effective_weight: float
    evaluation: FuzzyValue
    score_contribution: float


class GroupContribution(StrictModel):
    group_id: str
    group_weight: float
    group_value: FuzzyValue
    score_contribution: float


class AlternativeExplanation(StrictModel):
    alternative_id: str
    final_value: FuzzyValue
    ranking_value: float
    groups: list[GroupContribution]
    experts: list[ExpertContribution]
    reconstruction_error: float


class Disagreement(StrictModel):
    expert_a_id: str
    expert_b_id: str
    alternative_id: str
    distance: float
    same_group: bool


class RemovalInfluence(StrictModel):
    removed_id: str
    leader_without: str | None
    leader_changed: bool | None


class DecisionExplanation(StrictModel):
    run_id: str
    leader_id: str
    alternatives: list[AlternativeExplanation]
    strongest_disagreements: list[Disagreement]
    expert_influence: list[RemovalInfluence]
    group_influence: list[RemovalInfluence]
    influence_method: str = "fixed_group_and_weight_renormalization"
