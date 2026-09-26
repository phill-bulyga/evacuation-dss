import random

import pytest

from app.decision.schemas.models import DecisionConfiguration, TrustRelation
from app.decision.trust.propagation import BoundedMaxProductTrust


def brute_indirect(
    source: str,
    target: str,
    relations: list[TrustRelation],
    max_hops: int,
    decay: float,
) -> float | None:
    adjacency: dict[str, list[tuple[str, float]]] = {}
    for relation in relations:
        adjacency.setdefault(relation.source_expert_id, []).append(
            (relation.target_expert_id, relation.value)
        )
    candidates = []

    def visit(current: str, product: float, hops: int) -> None:
        if hops >= 2 and current == target:
            candidates.append(product * decay ** (hops - 1))
        if hops == max_hops:
            return
        for next_id, value in adjacency.get(current, []):
            visit(next_id, product * value, hops + 1)

    visit(source, 1, 0)
    return max(candidates) if candidates else None


def test_matrix_matches_reference_walk_enumeration() -> None:
    randomizer = random.Random(42)
    experts = ["a", "b", "c", "d"]
    for _ in range(25):
        relations = [
            TrustRelation(
                source_expert_id=source,
                target_expert_id=target,
                value=randomizer.choice([0, 0.2, 0.5, 0.8, 1]),
            )
            for source in experts
            for target in experts
            if source != target and randomizer.random() < 0.45
        ]
        decay = randomizer.choice([0.5, 0.8, 1])
        config = DecisionConfiguration(trust_max_hops=4, trust_decay=decay)
        result = BoundedMaxProductTrust().calculate(experts, relations, config)
        for source_index, source in enumerate(experts):
            for target_index, target in enumerate(experts):
                if source == target:
                    assert result.indirect[source_index][target_index] is None
                    continue
                expected = brute_indirect(source, target, relations, 4, decay)
                actual = result.indirect[source_index][target_index]
                if expected is None:
                    assert actual is None
                else:
                    assert actual == pytest.approx(expected)
        for path in result.indirect_paths:
            assert len(path.path) == len(set(path.path))
