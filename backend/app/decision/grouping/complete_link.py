from app.decision.schemas.models import DecisionConfiguration, FuzzyValue, TrustMatrixResult


def fuzzy_distance(left: FuzzyValue, right: FuzzyValue) -> float:
    return (
        abs(left.low - right.low) + abs(left.mode - right.mode) + abs(left.high - right.high)
    ) / 3


class CompleteLinkGrouping:
    def group(
        self,
        expert_ids: list[str],
        values: dict[tuple[str, str], FuzzyValue],
        alternative_ids: list[str],
        trust: TrustMatrixResult,
        config: DecisionConfiguration,
    ) -> list[list[str]]:
        positions = {expert_id: index for index, expert_id in enumerate(expert_ids)}
        distances: dict[tuple[str, str], float] = {}
        for index, left in enumerate(expert_ids):
            for right in expert_ids[index + 1 :]:
                evaluation_distance = sum(
                    fuzzy_distance(values[left, alternative], values[right, alternative])
                    for alternative in alternative_ids
                ) / len(alternative_ids)
                direct_values = [
                    value
                    for value in (
                        trust.effective[positions[left]][positions[right]],
                        trust.effective[positions[right]][positions[left]],
                    )
                    if value is not None
                ]
                distance = evaluation_distance
                if direct_values:
                    fraction = config.grouping_evaluation_fraction
                    distance = fraction * evaluation_distance + (1 - fraction) * (
                        1 - sum(direct_values) / len(direct_values)
                    )
                distances[left, right] = distance
        groups = {index: [expert_id] for index, expert_id in enumerate(expert_ids)}
        cluster_distances = {
            (positions[left], positions[right]): distance
            for (left, right), distance in distances.items()
        }
        active = list(groups)
        while len(active) > 1:
            distance, left_index, right_index = min(
                (cluster_distances[left, right], left, right)
                for offset, left in enumerate(active)
                for right in active[offset + 1 :]
            )
            if distance > config.grouping_threshold:
                break
            groups[left_index] += groups[right_index]
            for other in active:
                if other in (left_index, right_index):
                    continue
                left_key = (min(left_index, other), max(left_index, other))
                right_key = (min(right_index, other), max(right_index, other))
                cluster_distances[left_key] = max(
                    cluster_distances[left_key], cluster_distances[right_key]
                )
            active.remove(right_index)
            del groups[right_index]
        return [sorted(groups[index], key=positions.__getitem__) for index in active]
