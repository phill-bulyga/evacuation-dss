import itertools
from collections import Counter

from app.decision.schemas.history import RunDetail
from app.decision.schemas.sensitivity import (
    SensitivityCase,
    SensitivityReport,
    SensitivityRequest,
)
from app.decision.services.service import GroupDecisionService


def analyze_sensitivity(
    run: RunDetail, grid: SensitivityRequest, service: GroupDecisionService
) -> SensitivityReport:
    base_config = run.request.configuration
    trust_fractions = grid.trust_weight_fractions or [base_config.trust_weight_fraction]
    consensus_fractions = grid.consensus_weight_fractions or [base_config.consensus_weight_fraction]
    thresholds = grid.grouping_thresholds or [base_config.grouping_threshold]
    trust = service.trust_strategy.calculate(
        sorted(expert.id for expert in run.request.experts),
        run.request.trust_relations,
        base_config,
    )
    cases = []
    for trust_fraction, consensus_fraction, threshold in itertools.product(
        trust_fractions, consensus_fractions, thresholds
    ):
        config = base_config.model_copy(
            update={
                "trust_weight_fraction": trust_fraction,
                "consensus_weight_fraction": consensus_fraction,
                "grouping_threshold": threshold,
            }
        )
        variant = run.request.model_copy(update={"configuration": config})
        result = service._evaluate_with_trust(variant, trust)
        cases.append(
            SensitivityCase(
                configuration=config,
                ranking=result.ranking,
                leader_id=result.ranking[0],
                leader_changed=result.ranking[0] != run.result.ranking[0],
                scores={
                    score.alternative_id: score.ranking_value for score in result.alternative_scores
                },
            )
        )
    counts = Counter(case.leader_id for case in cases)
    return SensitivityReport(
        run_id=run.id,
        baseline_leader_id=run.result.ranking[0],
        cases=cases,
        leader_counts=dict(sorted(counts.items())),
        leader_stable=len(counts) == 1 and run.result.ranking[0] in counts,
    )
