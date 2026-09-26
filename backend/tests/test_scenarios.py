import pytest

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


def test_weighted_fuzzy_aggregation_has_known_result() -> None:
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=[Expert(id="a", base_weight=1), Expert(id="b", base_weight=2)],
            alternatives=[Alternative(id="x", name="X")],
            evaluations=[
                ExpertEvaluation(
                    expert_id="a",
                    alternative_id="x",
                    value=FuzzyValue(low=0.1, mode=0.2, high=0.3),
                ),
                ExpertEvaluation(
                    expert_id="b",
                    alternative_id="x",
                    value=FuzzyValue(low=0.4, mode=0.5, high=0.6),
                ),
            ],
        )
    )
    value = result.alternative_scores[0].value
    assert value.low == pytest.approx(0.3)
    assert value.mode == pytest.approx(0.4)
    assert value.high == pytest.approx(0.5)


def test_full_mutual_trust_preserves_equal_weights() -> None:
    experts = [Expert(id=expert_id) for expert_id in ("a", "b", "c")]
    relations = [
        TrustRelation(source_expert_id=source.id, target_expert_id=target.id, value=1)
        for source in experts
        for target in experts
        if source.id != target.id
    ]
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=experts,
            alternatives=[Alternative(id="x", name="X")],
            evaluations=[
                ExpertEvaluation(
                    expert_id=expert.id,
                    alternative_id="x",
                    value=FuzzyValue(low=0.5, mode=0.5, high=0.5),
                )
                for expert in experts
            ],
            trust_relations=relations,
            configuration=DecisionConfiguration(trust_decay=1),
        )
    )
    assert all(
        item.resulting_weight == pytest.approx(1 / 3) for item in result.expert_characteristics
    )
    assert all(path.value <= 1 for path in result.trust_matrix.indirect_paths)


@pytest.mark.parametrize("count", [10, 25, 50, 100, 250])
def test_all_required_expert_counts_complete(count: int) -> None:
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=[Expert(id=f"e{index:03}") for index in range(count)],
            alternatives=[Alternative(id="x", name="X"), Alternative(id="y", name="Y")],
            evaluations=[
                ExpertEvaluation(
                    expert_id=f"e{index:03}",
                    alternative_id=alternative,
                    value=FuzzyValue(low=value, mode=value, high=value),
                )
                for index in range(count)
                for alternative, value in (
                    ("x", (index % 17) / 16),
                    ("y", (index % 13) / 12),
                )
            ],
        )
    )
    assert len(result.expert_characteristics) == count
    assert sorted(result.ranking) == ["x", "y"]
    assert 0 <= result.consensus.integral <= 1
    assert sum(group.weight for group in result.expert_groups) == pytest.approx(1)
