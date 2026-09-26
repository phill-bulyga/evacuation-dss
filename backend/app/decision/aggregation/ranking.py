from app.decision.aggregation.weighted import WeightedFuzzyMean
from app.decision.schemas.models import (
    AlternativeScore,
    DecisionConfiguration,
    Expert,
    FuzzyValue,
)


def ranking_value(value: FuzzyValue) -> float:
    return (value.low + value.mode + value.high) / 3


def rank(
    values: dict[str, FuzzyValue], config: DecisionConfiguration
) -> tuple[list[str], list[AlternativeScore]]:
    order = sorted(
        values, key=lambda alternative: (-ranking_value(values[alternative]), alternative)
    )
    scores = [
        AlternativeScore(
            alternative_id=alternative,
            value=values[alternative],
            ranking_value=ranking_value(values[alternative]),
            rank=index + 1,
            close_to_previous=(
                index > 0
                and ranking_value(values[order[index - 1]]) - ranking_value(values[alternative])
                <= config.ranking_tolerance
            ),
        )
        for index, alternative in enumerate(order)
    ]
    return order, scores


def baseline_order(
    experts: list[Expert],
    alternative_ids: list[str],
    values: dict[tuple[str, str], FuzzyValue],
    weights: dict[str, float],
) -> list[str]:
    operator = WeightedFuzzyMean()
    baseline = {
        alternative: operator.aggregate(
            [values[expert.id, alternative] for expert in experts],
            [weights[expert.id] for expert in experts],
        )
        for alternative in alternative_ids
    }
    return sorted(
        alternative_ids,
        key=lambda alternative: (-ranking_value(baseline[alternative]), alternative),
    )
