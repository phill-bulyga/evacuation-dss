import unittest

from app.decision import GroupDecisionService
from app.decision.domain.exceptions import InvalidEvaluationError, InvalidTrustRelationError
from app.decision.schemas.models import (
    Alternative,
    DecisionConfiguration,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustRelation,
)


def evaluation(expert: str, alternative: str, value: float) -> ExpertEvaluation:
    return ExpertEvaluation(
        expert_id=expert,
        alternative_id=alternative,
        value=FuzzyValue(low=value, mode=value, high=value),
    )


class GroupDecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = GroupDecisionService()

    def test_single_expert_and_alternative(self) -> None:
        result = self.service.evaluate(
            GroupDecisionRequest(
                experts=[Expert(id="e1")],
                alternatives=[Alternative(id="a1", name="Route 1")],
                evaluations=[evaluation("e1", "a1", 0.7)],
            )
        )
        self.assertEqual(result.ranking, ["a1"])
        self.assertAlmostEqual(result.alternative_scores[0].ranking_value, 0.7)
        self.assertEqual(result.consensus.integral, 1)
        self.assertEqual(result.expert_groups[0].weight, 1)

    def test_indirect_trust_and_direct_priority(self) -> None:
        request = GroupDecisionRequest(
            experts=[Expert(id="a"), Expert(id="b"), Expert(id="c")],
            alternatives=[Alternative(id="x", name="X")],
            evaluations=[evaluation(expert, "x", 0.5) for expert in ("a", "b", "c")],
            trust_relations=[
                TrustRelation(source_expert_id="a", target_expert_id="b", value=0.8),
                TrustRelation(source_expert_id="b", target_expert_id="c", value=0.5),
            ],
        )
        result = self.service.evaluate(request)
        self.assertAlmostEqual(result.trust_matrix.indirect[0][2], 0.32)
        self.assertAlmostEqual(result.trust_matrix.effective[0][2], 0.32)
        self.assertEqual(result.trust_matrix.indirect_paths[0].path, ["a", "b", "c"])
        direct_request = request.model_copy(
            update={
                "trust_relations": request.trust_relations
                + [TrustRelation(source_expert_id="a", target_expert_id="c", value=0.1)]
            }
        )
        direct_result = self.service.evaluate(direct_request)
        self.assertAlmostEqual(direct_result.trust_matrix.indirect[0][2], 0.32)
        self.assertEqual(direct_result.trust_matrix.effective[0][2], 0.1)

    def test_opposing_groups_and_integral_consensus(self) -> None:
        result = self.service.evaluate(
            GroupDecisionRequest(
                experts=[Expert(id=expert) for expert in ("a", "b", "c", "d")],
                alternatives=[Alternative(id="x", name="X")],
                evaluations=[
                    evaluation("a", "x", 0),
                    evaluation("b", "x", 0),
                    evaluation("c", "x", 1),
                    evaluation("d", "x", 1),
                ],
            )
        )
        self.assertEqual(len(result.expert_groups), 2)
        self.assertEqual(result.consensus.group, {"g1": 1, "g2": 1})
        self.assertAlmostEqual(result.consensus.integral, 1 / 3)
        self.assertAlmostEqual(result.alternative_scores[0].ranking_value, 0.5)

    def test_infeasible_alternative_and_close_ranks(self) -> None:
        result = self.service.evaluate(
            GroupDecisionRequest(
                experts=[Expert(id="e")],
                alternatives=[
                    Alternative(id="x", name="X"),
                    Alternative(id="y", name="Y"),
                    Alternative(id="z", name="Z", feasible=False),
                ],
                evaluations=[evaluation("e", "x", 0.7), evaluation("e", "y", 0.6995)],
            )
        )
        self.assertEqual(result.ranking, ["x", "y"])
        self.assertTrue(result.alternative_scores[1].close_to_previous)

    def test_reject_missing_evaluation_and_invalid_trust(self) -> None:
        base = GroupDecisionRequest(
            experts=[Expert(id="a"), Expert(id="b")],
            alternatives=[Alternative(id="x", name="X")],
            evaluations=[evaluation("a", "x", 0.5)],
        )
        with self.assertRaises(InvalidEvaluationError):
            self.service.evaluate(base)
        invalid = base.model_copy(
            update={
                "evaluations": base.evaluations + [evaluation("b", "x", 0.5)],
                "trust_relations": [
                    TrustRelation(source_expert_id="a", target_expert_id="a", value=1)
                ],
            }
        )
        with self.assertRaises(InvalidTrustRelationError):
            self.service.evaluate(invalid)

    def test_determinism(self) -> None:
        request = GroupDecisionRequest(
            experts=[Expert(id="z"), Expert(id="a")],
            alternatives=[Alternative(id="y", name="Y"), Alternative(id="x", name="X")],
            evaluations=[
                evaluation("z", "y", 0.6),
                evaluation("z", "x", 0.5),
                evaluation("a", "y", 0.8),
                evaluation("a", "x", 0.4),
            ],
            configuration=DecisionConfiguration(),
        )
        self.assertEqual(self.service.evaluate(request), self.service.evaluate(request))


if __name__ == "__main__":
    unittest.main()
