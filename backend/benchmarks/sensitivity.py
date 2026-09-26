import itertools
import json
from collections import Counter

from app.decision import GroupDecisionService
from app.decision.schemas.models import (
    Alternative,
    DecisionConfiguration,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustRelation,
)


def scenario(name: str) -> GroupDecisionRequest:
    if name == "unanimous":
        scores = [(0.8, 0.2)] * 4
        relations: list[TrustRelation] = []
    elif name == "majority":
        scores = [(0.9, 0.1)] * 3 + [(0.1, 0.9)] * 2
        relations = []
    else:
        scores = [(0.9, 0.2), (0.8, 0.3), (0.2, 0.9), (0.1, 0.8)]
        relations = [
            TrustRelation(source_expert_id="e2", target_expert_id="e0", value=1),
            TrustRelation(source_expert_id="e3", target_expert_id="e1", value=1),
            TrustRelation(source_expert_id="e0", target_expert_id="e1", value=0.8),
        ]
    evaluations = [
        ExpertEvaluation(
            expert_id=f"e{index}",
            alternative_id=alternative,
            value=FuzzyValue(low=value, mode=value, high=value),
        )
        for index, (left, right) in enumerate(scores)
        for alternative, value in (("a", left), ("b", right))
    ]
    return GroupDecisionRequest(
        experts=[Expert(id=f"e{index}") for index in range(len(scores))],
        alternatives=[Alternative(id="a", name="A"), Alternative(id="b", name="B")],
        evaluations=evaluations,
        trust_relations=relations,
    )


def main() -> None:
    service = GroupDecisionService()
    report = []
    for name in ("unanimous", "majority", "trust_conflict"):
        base = scenario(name)
        leaders: Counter[str] = Counter()
        score_ranges: dict[str, list[float]] = {"a": [], "b": []}
        for decay, trust_fraction, threshold, consensus_fraction in itertools.product(
            (0.6, 0.8, 1.0),
            (0.0, 0.2, 0.5),
            (0.1, 0.2, 0.3),
            (0.0, 0.1, 0.3),
        ):
            config = DecisionConfiguration(
                trust_decay=decay,
                trust_weight_fraction=trust_fraction,
                grouping_threshold=threshold,
                consensus_weight_fraction=consensus_fraction,
            )
            result = service.evaluate(base.model_copy(update={"configuration": config}))
            leaders[result.ranking[0]] += 1
            for score in result.alternative_scores:
                score_ranges[score.alternative_id].append(score.ranking_value)
        report.append(
            {
                "scenario": name,
                "configurations": sum(leaders.values()),
                "leader_counts": dict(leaders),
                "score_ranges": {
                    alternative: [min(values), max(values)]
                    for alternative, values in score_ranges.items()
                },
            }
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
