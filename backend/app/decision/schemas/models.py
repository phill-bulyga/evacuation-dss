from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class FuzzyValue(StrictModel):
    low: float = Field(ge=0, le=1)
    mode: float = Field(ge=0, le=1)
    high: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def ordered(self) -> "FuzzyValue":
        if self.low > self.mode or self.mode > self.high:
            raise ValueError("Fuzzy value must satisfy low <= mode <= high")
        return self


class Expert(StrictModel):
    id: str = Field(min_length=1, max_length=128)
    base_weight: float = Field(default=1, gt=0)
    metadata: dict[str, str] = Field(default_factory=dict)


class Alternative(StrictModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    feasible: bool = True
    metadata: dict[str, str] = Field(default_factory=dict)


class ExpertEvaluation(StrictModel):
    expert_id: str
    alternative_id: str
    value: FuzzyValue


class TrustRelation(StrictModel):
    source_expert_id: str
    target_expert_id: str
    value: float = Field(ge=0, le=1)


class MissingEvaluationPolicy(StrEnum):
    REJECT = "reject"


class DecisionConfiguration(StrictModel):
    trust_strategy: Literal["bounded_max_product"] = "bounded_max_product"
    grouping_strategy: Literal["complete_link"] = "complete_link"
    consensus_strategy: Literal["pairwise_distance"] = "pairwise_distance"
    aggregation_strategy: Literal["weighted_fuzzy_mean"] = "weighted_fuzzy_mean"
    trust_max_hops: int = Field(default=3, ge=2, le=10)
    trust_decay: float = Field(default=0.8, gt=0, le=1)
    trust_weight_fraction: float = Field(default=0.2, ge=0, le=0.5)
    grouping_evaluation_fraction: float = Field(default=0.8, ge=0.5, le=1)
    grouping_threshold: float = Field(default=0.2, ge=0, le=1)
    consensus_weight_fraction: float = Field(default=0.1, ge=0, le=0.3)
    ranking_tolerance: float = Field(default=0.001, ge=0, le=0.1)
    missing_evaluation_policy: MissingEvaluationPolicy = MissingEvaluationPolicy.REJECT


class GroupDecisionRequest(StrictModel):
    experts: list[Expert] = Field(min_length=1)
    alternatives: list[Alternative] = Field(min_length=1)
    evaluations: list[ExpertEvaluation]
    trust_relations: list[TrustRelation] = Field(default_factory=list)
    configuration: DecisionConfiguration = Field(default_factory=DecisionConfiguration)


class TrustPath(StrictModel):
    source_expert_id: str
    target_expert_id: str
    path: list[str]
    value: float


class TrustMatrixResult(StrictModel):
    expert_ids: list[str]
    direct: list[list[float | None]]
    indirect: list[list[float | None]]
    effective: list[list[float | None]]
    indirect_paths: list[TrustPath]


class ExpertCharacteristic(StrictModel):
    expert_id: str
    incoming_trust: float
    base_weight: float
    resulting_weight: float
    group_id: str


class ExpertGroup(StrictModel):
    id: str
    expert_ids: list[str]
    consensus: float
    weight: float


class LocalConsensus(StrictModel):
    group_id: str
    expert_id: str
    alternative_id: str
    value: float


class ConsensusResult(StrictModel):
    local: list[LocalConsensus]
    group: dict[str, float]
    integral: float


class GroupAlternativeScore(StrictModel):
    group_id: str
    alternative_id: str
    value: FuzzyValue


class AlternativeScore(StrictModel):
    alternative_id: str
    value: FuzzyValue
    ranking_value: float
    rank: int
    close_to_previous: bool


class GroupDecisionResult(StrictModel):
    ranking: list[str]
    alternative_scores: list[AlternativeScore]
    expert_groups: list[ExpertGroup]
    expert_characteristics: list[ExpertCharacteristic]
    consensus: ConsensusResult
    trust_matrix: TrustMatrixResult
    aggregation_details: list[GroupAlternativeScore]
    diagnostics: list[str]
