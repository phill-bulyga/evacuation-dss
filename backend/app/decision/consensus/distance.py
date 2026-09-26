from app.decision.grouping.complete_link import fuzzy_distance
from app.decision.schemas.models import (
    ConsensusResult,
    ExpertGroup,
    FuzzyValue,
    LocalConsensus,
)


class PairwiseDistanceConsensus:
    def calculate(
        self,
        groups: list[ExpertGroup],
        values: dict[tuple[str, str], FuzzyValue],
        alternative_ids: list[str],
        weights: dict[str, float],
    ) -> ConsensusResult:
        local: list[LocalConsensus] = []
        group_results: dict[str, float] = {}
        for group in groups:
            members = group.expert_ids
            for expert_id in members:
                peers = [peer for peer in members if peer != expert_id]
                peer_total = sum(weights[peer] for peer in peers)
                for alternative_id in alternative_ids:
                    distance = (
                        sum(
                            weights[peer]
                            * fuzzy_distance(
                                values[expert_id, alternative_id], values[peer, alternative_id]
                            )
                            for peer in peers
                        )
                        / peer_total
                        if peers
                        else 0.0
                    )
                    local.append(
                        LocalConsensus(
                            group_id=group.id,
                            expert_id=expert_id,
                            alternative_id=alternative_id,
                            value=1 - distance,
                        )
                    )
            group_results[group.id] = self._pair_consensus(
                members, values, alternative_ids, weights
            )
        all_members = [member for group in groups for member in group.expert_ids]
        integral = self._pair_consensus(all_members, values, alternative_ids, weights)
        return ConsensusResult(local=local, group=group_results, integral=integral)

    def _pair_consensus(
        self,
        members: list[str],
        values: dict[tuple[str, str], FuzzyValue],
        alternative_ids: list[str],
        weights: dict[str, float],
    ) -> float:
        weighted_distance = 0.0
        pair_weight = 0.0
        for index, left in enumerate(members):
            for right in members[index + 1 :]:
                weight = weights[left] * weights[right]
                distance = sum(
                    fuzzy_distance(values[left, alternative], values[right, alternative])
                    for alternative in alternative_ids
                ) / len(alternative_ids)
                weighted_distance += weight * distance
                pair_weight += weight
        return 1 - weighted_distance / pair_weight if pair_weight else 1.0
