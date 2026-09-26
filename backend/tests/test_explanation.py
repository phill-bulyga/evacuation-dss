import pytest

from app.decision import GroupDecisionService
from app.decision.schemas.models import (
    Alternative,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
)
from app.decision.services.explanation import explain_decision


def test_contributions_reconstruct_scores_and_show_influence() -> None:
    request = GroupDecisionRequest(
        experts=[Expert(id="a"), Expert(id="b")],
        alternatives=[Alternative(id="x", name="X"), Alternative(id="y", name="Y")],
        evaluations=[
            ExpertEvaluation(
                expert_id=expert_id,
                alternative_id=alternative_id,
                value=FuzzyValue(low=value, mode=value, high=value),
            )
            for expert_id, alternative_id, value in (
                ("a", "x", 1),
                ("a", "y", 0),
                ("b", "x", 0),
                ("b", "y", 1),
            )
        ],
    )
    result = GroupDecisionService().evaluate(request)
    explanation = explain_decision("run-1", request, result)
    assert explanation.leader_id == "x"
    for alternative in explanation.alternatives:
        assert sum(item.score_contribution for item in alternative.experts) == pytest.approx(
            alternative.ranking_value
        )
        assert sum(item.score_contribution for item in alternative.groups) == pytest.approx(
            alternative.ranking_value
        )
        assert alternative.reconstruction_error < 1e-12
    assert explanation.strongest_disagreements[0].distance == 1
    assert explanation.expert_influence[0].leader_without == "y"
    assert explanation.expert_influence[0].leader_changed is True
    assert explanation.expert_influence[1].leader_without == "x"
