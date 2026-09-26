from app.decision.aggregation.ranking import baseline_order, rank
from app.decision.aggregation.weighted import WeightedFuzzyMean
from app.decision.aggregation.weights import expert_weights, weighted_groups
from app.decision.consensus.distance import PairwiseDistanceConsensus
from app.decision.domain.exceptions import (
    InvalidEvaluationError,
    InvalidExpertError,
    InvalidTrustRelationError,
    ValidationError,
)
from app.decision.grouping.complete_link import CompleteLinkGrouping
from app.decision.interfaces import (
    AggregationOperator,
    ConsensusStrategy,
    ExpertGroupingStrategy,
    TrustPropagationStrategy,
)
from app.decision.schemas.models import (
    AlternativeScore,
    ExpertCharacteristic,
    ExpertGroup,
    FuzzyValue,
    GroupAlternativeScore,
    GroupDecisionRequest,
    GroupDecisionResult,
    TrustMatrixResult,
)
from app.decision.services.validation import inspect_request
from app.decision.trust.propagation import BoundedMaxProductTrust


class GroupDecisionService:
    def __init__(
        self,
        trust_strategy: TrustPropagationStrategy | None = None,
        grouping_strategy: ExpertGroupingStrategy | None = None,
        consensus_strategy: ConsensusStrategy | None = None,
        aggregation_operator: AggregationOperator | None = None,
    ) -> None:
        self.trust_strategy = trust_strategy or BoundedMaxProductTrust()
        self.grouping_strategy = grouping_strategy or CompleteLinkGrouping()
        self.consensus_strategy = consensus_strategy or PairwiseDistanceConsensus()
        self.aggregation_operator = aggregation_operator or WeightedFuzzyMean()

    def evaluate(self, request: GroupDecisionRequest) -> GroupDecisionResult:
        values, expert_ids, alternative_ids = self._validate(request)
        trust = self.trust_strategy.calculate(
            expert_ids, request.trust_relations, request.configuration
        )
        return self._calculate(request, values, expert_ids, alternative_ids, trust)

    def _evaluate_with_trust(
        self, request: GroupDecisionRequest, trust: TrustMatrixResult
    ) -> GroupDecisionResult:
        values, expert_ids, alternative_ids = self._validate(request)
        if trust.expert_ids != expert_ids:
            raise ValidationError("Precomputed trust matrix does not match expert IDs")
        return self._calculate(request, values, expert_ids, alternative_ids, trust)

    def _calculate(
        self,
        request: GroupDecisionRequest,
        values: dict[tuple[str, str], FuzzyValue],
        expert_ids: list[str],
        alternative_ids: list[str],
        trust: TrustMatrixResult,
    ) -> GroupDecisionResult:
        weights, incoming = expert_weights(request.experts, trust.effective, request.configuration)
        memberships = self.grouping_strategy.group(
            expert_ids, values, alternative_ids, trust, request.configuration
        )
        groups = [
            ExpertGroup(id=f"g{index + 1}", expert_ids=members, consensus=1, weight=0)
            for index, members in enumerate(memberships)
        ]
        consensus = self.consensus_strategy.calculate(groups, values, alternative_ids, weights)
        groups = weighted_groups(groups, weights, consensus.group, request.configuration)
        expert_groups = {expert_id: group.id for group in groups for expert_id in group.expert_ids}
        characteristics = [
            ExpertCharacteristic(
                expert_id=expert_id,
                incoming_trust=incoming[expert_id],
                base_weight=next(
                    expert.base_weight for expert in request.experts if expert.id == expert_id
                ),
                resulting_weight=weights[expert_id],
                group_id=expert_groups[expert_id],
            )
            for expert_id in expert_ids
        ]
        details: list[GroupAlternativeScore] = []
        final_values: dict[str, FuzzyValue] = {}
        for alternative_id in alternative_ids:
            group_values: list[FuzzyValue] = []
            for group in groups:
                group_value = self.aggregation_operator.aggregate(
                    [values[expert_id, alternative_id] for expert_id in group.expert_ids],
                    [weights[expert_id] for expert_id in group.expert_ids],
                )
                details.append(
                    GroupAlternativeScore(
                        group_id=group.id, alternative_id=alternative_id, value=group_value
                    )
                )
                group_values.append(group_value)
            final_values[alternative_id] = self.aggregation_operator.aggregate(
                group_values, [group.weight for group in groups]
            )
        order, scores = rank(final_values, request.configuration)
        diagnostics = self._diagnostics(request, values, weights, order, scores, consensus.integral)
        return GroupDecisionResult(
            ranking=order,
            alternative_scores=scores,
            expert_groups=groups,
            expert_characteristics=characteristics,
            consensus=consensus,
            trust_matrix=trust,
            aggregation_details=details,
            diagnostics=diagnostics,
        )

    def _validate(
        self, request: GroupDecisionRequest
    ) -> tuple[dict[tuple[str, str], FuzzyValue], list[str], list[str]]:
        report = inspect_request(request)
        if report.errors:
            issue = report.errors[0]
            if issue.code == "duplicate_expert":
                raise InvalidExpertError(issue.message)
            if "evaluation" in issue.code:
                raise InvalidEvaluationError(issue.message)
            if "trust" in issue.code:
                raise InvalidTrustRelationError(issue.message)
            raise ValidationError(issue.message)
        values = {
            (evaluation.expert_id, evaluation.alternative_id): evaluation.value
            for evaluation in request.evaluations
        }
        expert_ids = sorted(expert.id for expert in request.experts)
        alternative_ids = sorted(
            alternative.id for alternative in request.alternatives if alternative.feasible
        )
        return values, expert_ids, alternative_ids

    def _diagnostics(
        self,
        request: GroupDecisionRequest,
        values: dict[tuple[str, str], FuzzyValue],
        weights: dict[str, float],
        order: list[str],
        scores: list[AlternativeScore],
        integral_consensus: float,
    ) -> list[str]:
        notes: list[str] = []
        if len(request.experts) == 1:
            notes.append("Consensus of a single expert is defined as 1 by convention")
        if any(not alternative.feasible for alternative in request.alternatives):
            notes.append("Infeasible alternatives were excluded from ranking")
        if integral_consensus < 1 - request.configuration.grouping_threshold:
            notes.append("Expert opinions show material disagreement")
        if any(score.close_to_previous for score in scores):
            notes.append("At least two ranking values differ by no more than the tolerance")
        if baseline_order(request.experts, order, values, weights)[0] != order[0]:
            notes.append("Consensus weighting changed the leading alternative")
        return notes
