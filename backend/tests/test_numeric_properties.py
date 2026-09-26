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


def make_evaluation(expert: str, value: float) -> ExpertEvaluation:
    return ExpertEvaluation(
        expert_id=expert,
        alternative_id="route",
        value=FuzzyValue(low=value, mode=value, high=value),
    )


def test_local_group_and_integral_consensus_have_known_values() -> None:
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=[Expert(id="a"), Expert(id="b")],
            alternatives=[Alternative(id="route", name="Route")],
            evaluations=[make_evaluation("a", 0.2), make_evaluation("b", 0.3)],
        )
    )
    assert len(result.expert_groups) == 1
    assert [item.value for item in result.consensus.local] == pytest.approx([0.9, 0.9])
    assert result.consensus.group == {"g1": pytest.approx(0.9)}
    assert result.consensus.integral == pytest.approx(0.9)
    assert result.aggregation_details[0].value.mode == pytest.approx(0.25)
    assert result.alternative_scores[0].ranking_value == pytest.approx(0.25)


def test_absent_and_zero_trust_remain_distinct() -> None:
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=[Expert(id="a"), Expert(id="b"), Expert(id="c")],
            alternatives=[Alternative(id="route", name="Route")],
            evaluations=[make_evaluation(expert, 0.5) for expert in ("a", "b", "c")],
            trust_relations=[TrustRelation(source_expert_id="a", target_expert_id="b", value=0)],
        )
    )
    assert result.trust_matrix.direct[0][1] == 0
    assert result.trust_matrix.direct[0][2] is None
    assert result.trust_matrix.effective[0][1] == 0
    assert result.trust_matrix.effective[0][2] is None


def test_cycles_do_not_amplify_indirect_trust() -> None:
    result = GroupDecisionService().evaluate(
        GroupDecisionRequest(
            experts=[Expert(id=expert) for expert in ("a", "b", "c", "d")],
            alternatives=[Alternative(id="route", name="Route")],
            evaluations=[make_evaluation(expert, 0.5) for expert in ("a", "b", "c", "d")],
            trust_relations=[
                TrustRelation(source_expert_id="a", target_expert_id="b", value=1),
                TrustRelation(source_expert_id="b", target_expert_id="a", value=1),
                TrustRelation(source_expert_id="b", target_expert_id="c", value=0.5),
                TrustRelation(source_expert_id="c", target_expert_id="d", value=0.5),
            ],
            configuration=DecisionConfiguration(trust_max_hops=5, trust_decay=1),
        )
    )
    assert result.trust_matrix.indirect[0][3] == pytest.approx(0.25)
    path = next(
        item
        for item in result.trust_matrix.indirect_paths
        if item.source_expert_id == "a" and item.target_expert_id == "d"
    )
    assert path.path == ["a", "b", "c", "d"]


def test_consensus_weight_has_bounded_effect() -> None:
    request = GroupDecisionRequest(
        experts=[Expert(id=expert) for expert in ("a", "b", "c")],
        alternatives=[Alternative(id="route", name="Route")],
        evaluations=[
            make_evaluation("a", 0),
            make_evaluation("b", 0.1),
            make_evaluation("c", 0.9),
        ],
        configuration=DecisionConfiguration(consensus_weight_fraction=0.1),
    )
    result = GroupDecisionService().evaluate(request)
    assert result.consensus.group == {
        "g1": pytest.approx(0.9),
        "g2": pytest.approx(1),
    }
    expected = (0.05 * 2 * 0.99 + 0.9) / (2 * 0.99 + 1)
    assert result.alternative_scores[0].ranking_value == pytest.approx(expected)
    assert all(group.weight > 0 for group in result.expert_groups)
