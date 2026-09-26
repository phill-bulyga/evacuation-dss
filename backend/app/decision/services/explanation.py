from app.decision.aggregation.ranking import ranking_value
from app.decision.grouping.complete_link import fuzzy_distance
from app.decision.schemas.explanation import (
    AlternativeExplanation,
    DecisionExplanation,
    Disagreement,
    ExpertContribution,
    GroupContribution,
    RemovalInfluence,
)
from app.decision.schemas.models import FuzzyValue, GroupDecisionRequest, GroupDecisionResult


def explain_decision(
    run_id: str, request: GroupDecisionRequest, result: GroupDecisionResult
) -> DecisionExplanation:
    expert_weights = {
        item.expert_id: item.resulting_weight for item in result.expert_characteristics
    }
    group_by_expert = {
        expert_id: group for group in result.expert_groups for expert_id in group.expert_ids
    }
    effective_weights = {
        expert_id: group.weight
        * expert_weights[expert_id]
        / sum(expert_weights[member] for member in group.expert_ids)
        for expert_id, group in group_by_expert.items()
    }
    evaluations = {
        (item.expert_id, item.alternative_id): item.value for item in request.evaluations
    }
    group_values = {
        (item.group_id, item.alternative_id): item.value for item in result.aggregation_details
    }
    explanations = []
    for score in result.alternative_scores:
        alternative_id = score.alternative_id
        groups = [
            GroupContribution(
                group_id=group.id,
                group_weight=group.weight,
                group_value=group_values[group.id, alternative_id],
                score_contribution=group.weight
                * ranking_value(group_values[group.id, alternative_id]),
            )
            for group in result.expert_groups
        ]
        experts = [
            ExpertContribution(
                expert_id=expert_id,
                group_id=group_by_expert[expert_id].id,
                effective_weight=effective_weights[expert_id],
                evaluation=evaluations[expert_id, alternative_id],
                score_contribution=effective_weights[expert_id]
                * ranking_value(evaluations[expert_id, alternative_id]),
            )
            for expert_id in sorted(effective_weights)
        ]
        explanations.append(
            AlternativeExplanation(
                alternative_id=alternative_id,
                final_value=score.value,
                ranking_value=score.ranking_value,
                groups=groups,
                experts=experts,
                reconstruction_error=abs(
                    score.ranking_value - sum(item.score_contribution for item in experts)
                ),
            )
        )
    expert_ids = sorted(effective_weights)
    disagreements = [
        Disagreement(
            expert_a_id=left,
            expert_b_id=right,
            alternative_id=alternative_id,
            distance=fuzzy_distance(
                evaluations[left, alternative_id], evaluations[right, alternative_id]
            ),
            same_group=group_by_expert[left].id == group_by_expert[right].id,
        )
        for index, left in enumerate(expert_ids)
        for right in expert_ids[index + 1 :]
        for alternative_id in result.ranking
    ]
    disagreements.sort(
        key=lambda item: (-item.distance, item.alternative_id, item.expert_a_id, item.expert_b_id)
    )
    expert_influence = [
        _expert_removal(expert_id, result, evaluations, effective_weights)
        for expert_id in expert_ids
    ]
    group_influence = [
        _group_removal(group.id, result, group_values) for group in result.expert_groups
    ]
    return DecisionExplanation(
        run_id=run_id,
        leader_id=result.ranking[0],
        alternatives=explanations,
        strongest_disagreements=disagreements[:10],
        expert_influence=expert_influence,
        group_influence=group_influence,
    )


def _expert_removal(
    removed_id: str,
    result: GroupDecisionResult,
    evaluations: dict[tuple[str, str], FuzzyValue],
    weights: dict[str, float],
) -> RemovalInfluence:
    remaining = 1 - weights[removed_id]
    if remaining <= 1e-12:
        return RemovalInfluence(removed_id=removed_id, leader_without=None, leader_changed=None)
    scores = {
        alternative_id: sum(
            weight * ranking_value(evaluations[expert_id, alternative_id])
            for expert_id, weight in weights.items()
            if expert_id != removed_id
        )
        / remaining
        for alternative_id in result.ranking
    }
    leader = min(scores, key=lambda alternative_id: (-scores[alternative_id], alternative_id))
    return RemovalInfluence(
        removed_id=removed_id,
        leader_without=leader,
        leader_changed=leader != result.ranking[0],
    )


def _group_removal(
    removed_id: str,
    result: GroupDecisionResult,
    group_values: dict[tuple[str, str], FuzzyValue],
) -> RemovalInfluence:
    groups = [group for group in result.expert_groups if group.id != removed_id]
    remaining = sum(group.weight for group in groups)
    if remaining <= 1e-12:
        return RemovalInfluence(removed_id=removed_id, leader_without=None, leader_changed=None)
    scores = {
        alternative_id: sum(
            group.weight * ranking_value(group_values[group.id, alternative_id]) for group in groups
        )
        / remaining
        for alternative_id in result.ranking
    }
    leader = min(scores, key=lambda alternative_id: (-scores[alternative_id], alternative_id))
    return RemovalInfluence(
        removed_id=removed_id,
        leader_without=leader,
        leader_changed=leader != result.ranking[0],
    )
