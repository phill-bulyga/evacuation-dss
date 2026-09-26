from app.decision.schemas.history import AlternativeChange, RunComparison
from app.decision.schemas.models import GroupDecisionResult


def compare_results(
    old_run_id: str,
    old: GroupDecisionResult,
    new_run_id: str,
    new: GroupDecisionResult,
) -> RunComparison:
    old_scores = {score.alternative_id: score for score in old.alternative_scores}
    new_scores = {score.alternative_id: score for score in new.alternative_scores}
    alternatives = []
    for alternative_id in sorted(old_scores.keys() | new_scores.keys()):
        old_score = old_scores.get(alternative_id)
        new_score = new_scores.get(alternative_id)
        alternatives.append(
            AlternativeChange(
                alternative_id=alternative_id,
                old_rank=old_score.rank if old_score else None,
                new_rank=new_score.rank if new_score else None,
                old_score=old_score.ranking_value if old_score else None,
                new_score=new_score.ranking_value if new_score else None,
                score_delta=(
                    new_score.ranking_value - old_score.ranking_value
                    if old_score and new_score
                    else None
                ),
            )
        )
    return RunComparison(
        old_run_id=old_run_id,
        new_run_id=new_run_id,
        leader_changed=old.ranking[0] != new.ranking[0],
        old_leader_id=old.ranking[0],
        new_leader_id=new.ranking[0],
        consensus_delta=new.consensus.integral - old.consensus.integral,
        alternatives=alternatives,
    )
