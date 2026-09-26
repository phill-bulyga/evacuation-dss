from app.decision.schemas.models import (
    DecisionConfiguration,
    Expert,
    ExpertGroup,
)


def expert_weights(
    experts: list[Expert],
    matrix: list[list[float | None]],
    config: DecisionConfiguration,
) -> tuple[dict[str, float], dict[str, float]]:
    ordered = sorted(experts, key=lambda expert: expert.id)
    n = len(ordered)
    incoming = {
        expert.id: (
            sum(matrix[source][target] or 0 for source in range(n) if source != target) / (n - 1)
            if n > 1
            else 0.0
        )
        for target, expert in enumerate(ordered)
    }
    fraction = config.trust_weight_fraction
    raw = {
        expert.id: expert.base_weight * ((1 - fraction) + fraction * incoming[expert.id])
        for expert in ordered
    }
    total = sum(raw.values())
    return {expert_id: value / total for expert_id, value in raw.items()}, incoming


def weighted_groups(
    groups: list[ExpertGroup],
    expert_weights_by_id: dict[str, float],
    consensus_by_group: dict[str, float],
    config: DecisionConfiguration,
) -> list[ExpertGroup]:
    fraction = config.consensus_weight_fraction
    masses = {
        group.id: sum(expert_weights_by_id[expert_id] for expert_id in group.expert_ids)
        * ((1 - fraction) + fraction * consensus_by_group[group.id])
        for group in groups
    }
    total = sum(masses.values())
    return [
        group.model_copy(
            update={"consensus": consensus_by_group[group.id], "weight": masses[group.id] / total}
        )
        for group in groups
    ]
