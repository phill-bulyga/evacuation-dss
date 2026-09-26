from datetime import UTC, datetime

from app.decision import GroupDecisionService
from app.decision.schemas.history import RunDetail
from app.decision.schemas.models import (
    Alternative,
    DecisionConfiguration,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustMatrixResult,
    TrustRelation,
)
from app.decision.schemas.sensitivity import SensitivityRequest
from app.decision.services.sensitivity import analyze_sensitivity
from app.decision.trust.propagation import BoundedMaxProductTrust


class CountingTrust:
    def __init__(self) -> None:
        self.calls = 0
        self.inner = BoundedMaxProductTrust()

    def calculate(
        self,
        expert_ids: list[str],
        relations: list[TrustRelation],
        config: DecisionConfiguration,
    ) -> TrustMatrixResult:
        self.calls += 1
        return self.inner.calculate(expert_ids, relations, config)


def test_parameter_grid_reuses_trust_matrix() -> None:
    request = GroupDecisionRequest(
        experts=[Expert(id="a"), Expert(id="b")],
        alternatives=[Alternative(id="x", name="X")],
        evaluations=[
            ExpertEvaluation(
                expert_id=expert,
                alternative_id="x",
                value=FuzzyValue(low=score, mode=score, high=score),
            )
            for expert, score in (("a", 0.4), ("b", 0.8))
        ],
    )
    baseline = GroupDecisionService().evaluate(request)
    run = RunDetail(
        id="run-1",
        created_at=datetime.now(UTC),
        model_version="1.0.0",
        engine_version="0.3.0",
        request=request,
        result=baseline,
    )
    strategy = CountingTrust()
    service = GroupDecisionService(trust_strategy=strategy)
    report = analyze_sensitivity(
        run,
        SensitivityRequest(
            trust_weight_fractions=[0, 0.2, 0.5],
            consensus_weight_fractions=[0, 0.1],
        ),
        service,
    )
    assert strategy.calls == 1
    assert len(report.cases) == 6
    assert report.leader_stable is True
