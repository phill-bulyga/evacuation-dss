from typing import Protocol

from app.decision.schemas.models import (
    ConsensusResult,
    DecisionConfiguration,
    ExpertGroup,
    FuzzyValue,
    TrustMatrixResult,
    TrustRelation,
)


class TrustPropagationStrategy(Protocol):
    def calculate(
        self, expert_ids: list[str], relations: list[TrustRelation], config: DecisionConfiguration
    ) -> TrustMatrixResult: ...


class ExpertGroupingStrategy(Protocol):
    def group(
        self,
        expert_ids: list[str],
        values: dict[tuple[str, str], FuzzyValue],
        alternative_ids: list[str],
        trust: TrustMatrixResult,
        config: DecisionConfiguration,
    ) -> list[list[str]]: ...


class ConsensusStrategy(Protocol):
    def calculate(
        self,
        groups: list[ExpertGroup],
        values: dict[tuple[str, str], FuzzyValue],
        alternative_ids: list[str],
        weights: dict[str, float],
    ) -> ConsensusResult: ...


class AggregationOperator(Protocol):
    def aggregate(self, values: list[FuzzyValue], weights: list[float]) -> FuzzyValue: ...
