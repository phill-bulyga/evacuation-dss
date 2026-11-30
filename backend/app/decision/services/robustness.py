from collections import Counter
from random import Random

from app.core.version import ENGINE_VERSION
from app.decision.domain.exceptions import ValidationError
from app.decision.schemas.history import RunDetail
from app.decision.schemas.models import FuzzyValue
from app.decision.schemas.robustness import ExpertOmission, LeaderFrequencies, RobustnessReport
from app.decision.services.service import GroupDecisionService

NOISE_SEED = 42
MAX_SCORE_SHIFT = 0.05
MAX_CASES = 24
WORK_BUDGET = 1_000_000


def frequencies(leaders: list[str], baseline: str) -> LeaderFrequencies:
    counts = Counter(leaders)
    return LeaderFrequencies(
        cases=len(leaders),
        changed=len(leaders) - counts[baseline],
        leader_counts=dict(sorted(counts.items())),
    )


def shifted(value: FuzzyValue, delta: float) -> FuzzyValue:
    low, mode, high = (
        min(1.0, max(0.0, point + delta)) for point in (value.low, value.mode, value.high)
    )
    return FuzzyValue(low=low, mode=mode, high=high)


def analyze_robustness(run: RunDetail, service: GroupDecisionService) -> RobustnessReport:
    request = run.request
    feasible = {item.id for item in request.alternatives if item.feasible}
    expert_count = len(request.experts)
    work = expert_count**2 * len(feasible)
    if len(feasible) < 2:
        raise ValidationError("Для проверки нужны как минимум два допустимых маршрута")
    if work > WORK_BUDGET:
        raise ValidationError("Расчёт слишком велик для интерактивной проверки устойчивости")
    case_limit = min(MAX_CASES, WORK_BUDGET // work)

    baseline = service.evaluate(request)
    leader = baseline.ranking[0]
    rng = Random(NOISE_SEED)
    evaluations = sorted(
        request.evaluations, key=lambda item: (item.expert_id, item.alternative_id)
    )
    noise_leaders = []
    for _ in range(case_limit):
        noisy = [
            item.model_copy(
                update={
                    "value": shifted(item.value, rng.uniform(-MAX_SCORE_SHIFT, MAX_SCORE_SHIFT))
                }
            )
            if item.alternative_id in feasible
            else item
            for item in evaluations
        ]
        variant = request.model_copy(update={"evaluations": noisy})
        noise_leaders.append(
            service._evaluate_with_trust(variant, baseline.trust_matrix).ranking[0]
        )

    omissions = []
    if expert_count > 1:
        ids = sorted(item.id for item in request.experts)
        omitted_ids = (
            sorted(Random(NOISE_SEED).sample(ids, case_limit)) if expert_count > case_limit else ids
        )
        for expert_id in omitted_ids:
            reduced = request.model_copy(
                update={
                    "experts": [item for item in request.experts if item.id != expert_id],
                    "evaluations": [item for item in evaluations if item.expert_id != expert_id],
                    "trust_relations": [
                        item
                        for item in request.trust_relations
                        if expert_id not in (item.source_expert_id, item.target_expert_id)
                    ],
                }
            )
            omissions.append(
                ExpertOmission(expert_id=expert_id, leader_id=service.evaluate(reduced).ranking[0])
            )

    return RobustnessReport(
        run_id=run.id,
        engine_version=ENGINE_VERSION,
        saved_leader_id=run.result.ranking[0],
        baseline_leader_id=leader,
        noise_seed=NOISE_SEED,
        max_score_shift=MAX_SCORE_SHIFT,
        noise=frequencies(noise_leaders, leader),
        expert_count=expert_count,
        omission=frequencies([case.leader_id for case in omissions], leader),
        omitted_experts=omissions,
    )
