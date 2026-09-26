import argparse
import json
import statistics
import tracemalloc
from time import perf_counter

from app.decision import GroupDecisionService
from app.decision.schemas.models import (
    Alternative,
    Expert,
    ExpertEvaluation,
    FuzzyValue,
    GroupDecisionRequest,
    TrustRelation,
)


def build_request(count: int, topology: str) -> GroupDecisionRequest:
    experts = [Expert(id=f"e{index:03}") for index in range(count)]
    if topology == "chain":
        relations = [
            TrustRelation(
                source_expert_id=f"e{index:03}",
                target_expert_id=f"e{index + 1:03}",
                value=0.8,
            )
            for index in range(count - 1)
        ]
    elif topology == "dense":
        relations = [
            TrustRelation(
                source_expert_id=source.id,
                target_expert_id=target.id,
                value=0.8,
            )
            for source in experts
            for target in experts
            if source.id != target.id
        ]
    else:
        relations = []
    evaluations = [
        ExpertEvaluation(
            expert_id=f"e{index:03}",
            alternative_id=alternative,
            value=FuzzyValue(low=value, mode=value, high=value),
        )
        for index in range(count)
        for alternative, value in (
            ("a", (index % 17) / 16),
            ("b", (index % 13) / 12),
        )
    ]
    return GroupDecisionRequest(
        experts=experts,
        alternatives=[Alternative(id="a", name="A"), Alternative(id="b", name="B")],
        evaluations=evaluations,
        trust_relations=relations,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument(
        "--topologies",
        nargs="+",
        choices=["empty", "chain", "dense"],
        default=["empty", "chain"],
    )
    parser.add_argument("--counts", nargs="+", type=int, default=[10, 25, 50, 100, 250])
    parser.add_argument("--measure-memory", action="store_true")
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("repetitions must be positive")
    service = GroupDecisionService()
    records = []
    for count in args.counts:
        if count < 1:
            parser.error("counts must be positive")
        for topology in args.topologies:
            request = build_request(count, topology)
            durations = []
            peaks = []
            rankings = []
            for _ in range(args.repetitions):
                if args.measure_memory:
                    tracemalloc.start()
                start = perf_counter()
                result = service.evaluate(request)
                durations.append(perf_counter() - start)
                if args.measure_memory:
                    _, peak = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    peaks.append(peak)
                rankings.append(result.ranking)
            if any(ranking != rankings[0] for ranking in rankings):
                raise RuntimeError("Repeated execution changed the ranking")
            records.append(
                {
                    "experts": count,
                    "topology": topology,
                    "repetitions": args.repetitions,
                    "median_seconds": statistics.median(durations),
                    "max_seconds": max(durations),
                    "max_peak_bytes": max(peaks) if peaks else None,
                    "ranking": rankings[0],
                }
            )
    print(json.dumps(records, indent=2))


if __name__ == "__main__":
    main()
