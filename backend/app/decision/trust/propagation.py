import numpy as np
from numpy.typing import NDArray

from app.decision.schemas.models import (
    DecisionConfiguration,
    TrustMatrixResult,
    TrustPath,
    TrustRelation,
)


class BoundedMaxProductTrust:
    def calculate(
        self, expert_ids: list[str], relations: list[TrustRelation], config: DecisionConfiguration
    ) -> TrustMatrixResult:
        count = len(expert_ids)
        positions = {expert_id: index for index, expert_id in enumerate(expert_ids)}
        direct: list[list[float | None]] = [[None] * count for _ in range(count)]
        numeric_direct = np.full((count, count), -1.0, dtype=np.float64)
        for relation in relations:
            source = positions[relation.source_expert_id]
            target = positions[relation.target_expert_id]
            direct[source][target] = relation.value
            numeric_direct[source, target] = relation.value
        previous = numeric_direct
        best = np.full((count, count), -1.0, dtype=np.float64)
        best_hops = np.zeros((count, count), dtype=np.int32)
        predecessors: dict[int, NDArray[np.int32]] = {}
        for hop in range(2, config.trust_max_hops + 1):
            current = np.full((count, count), -1.0, dtype=np.float64)
            predecessor = np.full((count, count), -1, dtype=np.int32)
            for intermediary in range(count):
                source_values = previous[:, intermediary]
                target_values = numeric_direct[intermediary, :]
                if not np.any(source_values >= 0) or not np.any(target_values >= 0):
                    continue
                candidate = np.outer(source_values, target_values) * config.trust_decay
                valid = (source_values[:, None] >= 0) & (target_values[None, :] >= 0)
                better = valid & (candidate > current)
                current[better] = candidate[better]
                predecessor[better] = intermediary
            predecessors[hop] = predecessor
            improved = current > best
            best[improved] = current[improved]
            best_hops[improved] = hop
            previous = current
        indirect: list[list[float | None]] = [
            [
                float(best[source, target])
                if source != target and best[source, target] >= 0
                else None
                for target in range(count)
            ]
            for source in range(count)
        ]
        effective: list[list[float | None]] = [
            [
                direct[source][target]
                if direct[source][target] is not None
                else indirect[source][target]
                for target in range(count)
            ]
            for source in range(count)
        ]
        paths = [
            TrustPath(
                source_expert_id=expert_ids[source],
                target_expert_id=expert_ids[target],
                path=[
                    expert_ids[index]
                    for index in self._trace_path(
                        predecessors, source, target, int(best_hops[source, target])
                    )
                ],
                value=indirect[source][target],
            )
            for source in range(count)
            for target in range(count)
            if source != target
            and direct[source][target] is None
            and indirect[source][target] is not None
        ]
        paths.sort(key=lambda item: (item.source_expert_id, item.target_expert_id))
        return TrustMatrixResult(
            expert_ids=expert_ids,
            direct=direct,
            indirect=indirect,
            effective=effective,
            indirect_paths=paths,
        )

    def _trace_path(
        self,
        predecessors: dict[int, NDArray[np.int32]],
        source: int,
        target: int,
        hop: int,
    ) -> list[int]:
        if hop == 1:
            return [source, target]
        intermediary = int(predecessors[hop][source, target])
        return [*self._trace_path(predecessors, source, intermediary, hop - 1), target]
