import argparse
import hashlib
import json
import random
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from app.core.version import ENGINE_VERSION, MODEL_VERSION
from app.decision import GroupDecisionService
from app.decision.schemas.models import (
    Alternative,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustRelation,
)
from app.decision.services.validation import inspect_request

PATTERNS = (
    "unanimous",
    "majority",
    "polarized",
    "trust_hub",
    "noisy",
    "high_uncertainty",
    "infeasible",
)
TOPOLOGIES = ("none", "chain", "cycle", "star", "sparse")
BASE_TIERS = (
    ("small", 32, 0),
    ("n10", 64, 10),
    ("n25", 64, 25),
    ("n50", 48, 50),
    ("n100", 32, 100),
    ("n250", 16, 250),
)
STRESS_SPECS = (
    (10, 2, "dense"),
    (25, 3, "dense"),
    (50, 4, "dense"),
    (100, 4, "dense"),
    (250, 4, "none"),
    (250, 4, "chain"),
    (250, 4, "cycle"),
    (250, 4, "dense"),
    (50, 10, "sparse"),
    (100, 10, "sparse"),
    (250, 8, "sparse"),
    (250, 8, "star"),
)


def fuzzy_value(mode: float, spread: float, randomizer: random.Random) -> FuzzyValue:
    left = spread * randomizer.uniform(0.6, 1)
    right = spread * randomizer.uniform(0.6, 1)
    center = round(mode, 6)
    return FuzzyValue(
        low=round(max(0, center - left), 6),
        mode=center,
        high=round(min(1, center + right), 6),
    )


def trust_relations(
    expert_ids: list[str], topology: str, randomizer: random.Random
) -> list[TrustRelation]:
    count = len(expert_ids)
    pairs: set[tuple[int, int]] = set()
    if count <= 1:
        return []
    if topology == "chain":
        pairs.update((index, index + 1) for index in range(count - 1))
    elif topology == "cycle":
        pairs.update((index, (index + 1) % count) for index in range(count))
    elif topology == "star":
        pairs.update((index, 0) for index in range(1, count))
        pairs.update((0, index) for index in range(1, count, 3))
    elif topology == "sparse":
        for source in range(count):
            targets = randomizer.sample(
                [target for target in range(count) if target != source],
                k=min(2, count - 1),
            )
            pairs.update((source, target) for target in targets)
    elif topology == "dense":
        pairs.update(
            (source, target)
            for source in range(count)
            for target in range(count)
            if source != target
        )
    return [
        TrustRelation(
            source_expert_id=expert_ids[source],
            target_expert_id=expert_ids[target],
            value=randomizer.choice((0, 0.25, 0.5, 0.75, 1))
            if (source + target) % 13 == 0
            else round(randomizer.uniform(0.3, 1), 6),
        )
        for source, target in sorted(pairs)
    ]


def build_request(
    expert_count: int,
    alternative_count: int,
    pattern: str,
    topology: str,
    seed: int,
) -> tuple[GroupDecisionRequest, str | None]:
    randomizer = random.Random(seed)
    expert_ids = [f"expert-{index:03}" for index in range(expert_count)]
    alternative_ids = [f"route-{index:02}" for index in range(alternative_count)]
    intended_leader = alternative_ids[0] if pattern == "unanimous" else None
    alternatives = [
        Alternative(
            id=alternative_id,
            name=f"Synthetic route {index + 1}",
            feasible=not (pattern == "infeasible" and index == alternative_count - 1 and index > 0),
            metadata={"exclusion_reason": "synthetic_blocked"}
            if pattern == "infeasible" and index == alternative_count - 1 and index > 0
            else {},
        )
        for index, alternative_id in enumerate(alternative_ids)
    ]
    experts = [
        Expert(id=expert_id, base_weight=randomizer.choice((0.75, 1, 1.25)))
        for expert_id in expert_ids
    ]
    evaluations = []
    for expert_index, expert_id in enumerate(expert_ids):
        for alternative_index, alternative in enumerate(alternatives):
            if not alternative.feasible:
                continue
            if pattern == "unanimous":
                mode = 0.82 if alternative_index == 0 else 0.28
                mode += randomizer.uniform(-0.04, 0.04)
            elif pattern == "majority":
                favored = (
                    0
                    if expert_index < max(1, expert_count * 2 // 3)
                    else min(1, alternative_count - 1)
                )
                mode = 0.82 if alternative_index == favored else 0.24
                mode += randomizer.uniform(-0.06, 0.06)
            elif pattern == "polarized":
                favored = expert_index % min(2, alternative_count)
                mode = 0.88 if alternative_index == favored else 0.16
                mode += randomizer.uniform(-0.05, 0.05)
            elif pattern == "trust_hub":
                favored = min(1, alternative_count - 1) if expert_index == 0 else 0
                mode = 0.85 if alternative_index == favored else 0.28
                mode += randomizer.uniform(-0.05, 0.05)
            elif pattern == "high_uncertainty":
                mode = randomizer.uniform(0.3, 0.7)
            else:
                mode = randomizer.uniform(0.1, 0.9)
            spread = (
                randomizer.uniform(0.12, 0.25)
                if pattern == "high_uncertainty"
                else randomizer.uniform(0, 0.08)
            )
            evaluations.append(
                ExpertEvaluation(
                    expert_id=expert_id,
                    alternative_id=alternative.id,
                    value=fuzzy_value(mode, spread, randomizer),
                )
            )
    actual_topology = "star" if pattern == "trust_hub" else topology
    request = GroupDecisionRequest(
        experts=experts,
        alternatives=alternatives,
        evaluations=evaluations,
        trust_relations=trust_relations(expert_ids, actual_topology, randomizer),
    )
    return request, intended_leader


def valid_record(
    case_id: str,
    tier: str,
    pattern: str,
    topology: str,
    seed: int,
    request: GroupDecisionRequest,
    intended_leader: str | None,
    service: GroupDecisionService,
) -> dict[str, Any]:
    result = service.evaluate(request)
    return {
        "id": case_id,
        "kind": "valid",
        "tier": tier,
        "pattern": pattern,
        "topology": topology,
        "seed": seed,
        "expert_count": len(request.experts),
        "alternative_count": len(request.alternatives),
        "trust_relation_count": len(request.trust_relations),
        "intended_leader": intended_leader,
        "request": request.model_dump(mode="json"),
        "baseline": {
            "ranking": result.ranking,
            "scores": {
                item.alternative_id: item.ranking_value for item in result.alternative_scores
            },
            "integral_consensus": result.consensus.integral,
            "group_count": len(result.expert_groups),
        },
    }


def invalid_record(
    case_id: str,
    source: dict[str, Any],
    error_type: str,
) -> dict[str, Any]:
    request_data = json.loads(json.dumps(source["request"]))
    if error_type == "missing_evaluation":
        request_data["evaluations"].pop()
    elif error_type == "duplicate_evaluation":
        request_data["evaluations"].append(request_data["evaluations"][0])
    elif error_type == "unknown_trust_reference":
        request_data["trust_relations"].append(
            {
                "source_expert_id": "unknown-expert",
                "target_expert_id": request_data["experts"][0]["id"],
                "value": 0.5,
            }
        )
    else:
        expert_id = request_data["experts"][0]["id"]
        request_data["trust_relations"].append(
            {"source_expert_id": expert_id, "target_expert_id": expert_id, "value": 0.5}
        )
    report = inspect_request(GroupDecisionRequest.model_validate(request_data))
    return {
        "id": case_id,
        "kind": "invalid",
        "tier": source["tier"],
        "pattern": error_type,
        "topology": source["topology"],
        "seed": source["seed"],
        "expert_count": source["expert_count"],
        "alternative_count": source["alternative_count"],
        "trust_relation_count": len(request_data["trust_relations"]),
        "intended_leader": None,
        "request": request_data,
        "expected_error_codes": sorted({issue.code for issue in report.errors}),
    }


def generate(seed: int, multiplier: int) -> Iterator[dict[str, Any]]:
    randomizer = random.Random(seed)
    service = GroupDecisionService()
    valid_sources: list[dict[str, Any]] = []
    for tier, base_count, fixed_experts in BASE_TIERS:
        for index in range(base_count * multiplier):
            expert_count = fixed_experts or (index % 5 + 1)
            alternative_count = 1 if tier == "small" and index == 0 else randomizer.randint(2, 6)
            pattern = PATTERNS[index % len(PATTERNS)]
            topology = TOPOLOGIES[(index // len(PATTERNS)) % len(TOPOLOGIES)]
            case_seed = randomizer.randrange(2**32)
            request, intended = build_request(
                expert_count, alternative_count, pattern, topology, case_seed
            )
            record = valid_record(
                f"{tier}-{index:04}",
                tier,
                pattern,
                "star" if pattern == "trust_hub" else topology,
                case_seed,
                request,
                intended,
                service,
            )
            if tier == "small" and index < 32 * multiplier:
                valid_sources.append(record)
            yield record
    for index in range(12 * multiplier):
        expert_count, alternative_count, topology = STRESS_SPECS[index % len(STRESS_SPECS)]
        pattern = PATTERNS[index % len(PATTERNS)]
        case_seed = randomizer.randrange(2**32)
        request, intended = build_request(
            expert_count, alternative_count, pattern, topology, case_seed
        )
        yield valid_record(
            f"stress-{index:04}",
            "stress",
            pattern,
            "star" if pattern == "trust_hub" else topology,
            case_seed,
            request,
            intended,
            service,
        )
    error_types = (
        "missing_evaluation",
        "duplicate_evaluation",
        "unknown_trust_reference",
        "self_trust",
    )
    for index in range(32 * multiplier):
        yield invalid_record(f"invalid-{index:04}", valid_sources[index], error_types[index % 4])


def write_dataset(output: Path, records: Iterable[dict[str, Any]], seed: int) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    cases_path = output / "cases.jsonl"
    digest = hashlib.sha256()
    kinds: Counter[str] = Counter()
    tiers: Counter[str] = Counter()
    patterns: Counter[str] = Counter()
    max_experts = 0
    max_alternatives = 0
    max_trust_relations = 0
    with cases_path.open("wb") as stream:
        for record in records:
            kinds[record["kind"]] += 1
            tiers[record["tier"]] += 1
            patterns[record["pattern"]] += 1
            max_experts = max(max_experts, record["expert_count"])
            max_alternatives = max(max_alternatives, record["alternative_count"])
            max_trust_relations = max(max_trust_relations, record["trust_relation_count"])
            line = (
                json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode()
            stream.write(line)
            digest.update(line)
    manifest = {
        "schema_version": "1.0",
        "generator_seed": seed,
        "engine_version": ENGINE_VERSION,
        "model_version": MODEL_VERSION,
        "case_count": kinds.total(),
        "valid_count": kinds["valid"],
        "invalid_count": kinds["invalid"],
        "tier_counts": dict(sorted(tiers.items())),
        "pattern_counts": dict(sorted(patterns.items())),
        "max_experts": max_experts,
        "max_alternatives": max_alternatives,
        "max_trust_relations": max_trust_relations,
        "cases_file": cases_path.name,
        "cases_sha256": digest.hexdigest(),
        "cases_bytes": cases_path.stat().st_size,
        "baseline_note": (
            "Baseline outputs are snapshots from this engine, "
            "not independent mathematical ground truth."
        ),
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("../datasets/synthetic/v1"))
    parser.add_argument("--seed", type=int, default=20260926)
    parser.add_argument("--multiplier", type=int, default=1)
    args = parser.parse_args()
    if args.multiplier < 1:
        parser.error("multiplier must be positive")
    manifest = write_dataset(args.output, generate(args.seed, args.multiplier), args.seed)
    print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
