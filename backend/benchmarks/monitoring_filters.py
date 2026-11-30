import argparse
import json
import platform
from collections import defaultdict, deque
from datetime import datetime
from hashlib import sha256
from math import sqrt
from pathlib import Path
from statistics import mean, median

from app.monitoring.fusion import METHOD_VERSION, FusionPolicy, Observation, build_state
from app.monitoring.preprocessing import normalize
from app.monitoring.scenarios import ScenarioConfig, Truth, generate, manifest, payload
from app.monitoring.schemas import SensorEvent
from app.monitoring.synchronization import window_end, window_starts

DEFAULT_SEEDS = (11, 23, 37, 53, 71)
SMOOTHING_SAMPLES = 3
HIGH_WATER_M = 2.0


def signal_metrics(
    points: list[tuple[float, float, bool]],
) -> dict[str, float | None]:
    errors = [value - expected for value, expected, _ in points]
    clean_high = [
        value >= HIGH_WATER_M
        for value, expected, injected in points
        if expected >= HIGH_WATER_M and not injected
    ]
    below_threshold = [
        value >= HIGH_WATER_M for value, expected, _ in points if expected < HIGH_WATER_M
    ]
    return {
        "mae_m": mean(abs(error) for error in errors) if errors else None,
        "rmse_m": sqrt(mean(error**2 for error in errors)) if errors else None,
        "clean_high_retention": mean(clean_high) if clean_high else None,
        "below_threshold_false_alert_rate": mean(below_threshold) if below_threshold else None,
    }


def compare(seed: int, policy: FusionPolicy) -> dict[str, object]:
    config = ScenarioConfig(
        kind="flood",
        seed=seed,
        duration_seconds=120,
        sensor_count=3,
        frequency_hz=1,
        noise=0.03,
        missing=0.1,
        outliers=0.05,
    )
    plan = generate(config)
    truth = {(point.source, point.event_id): point for point in plan.truth}
    windows: dict[datetime, list[Observation]] = defaultdict(list)
    truth_by_id: dict[int, Truth] = {}
    history: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=SMOOTHING_SAMPLES))
    points: dict[str, list[tuple[float, float, bool]]] = {
        "monitoring_preserved": [],
        "moving_mean": [],
        "moving_median": [],
    }
    injected_ids: set[int] = set()
    flagged_ids: set[int] = set()

    for raw_id, entry in enumerate(plan.events, start=1):
        if entry.payload["modality"] != "sensor":
            continue

        event = SensorEvent.model_validate_json(payload(entry, "filter-study", config))
        measurement = normalize(event.measurements[0])
        (start,) = window_starts(event.event_time, policy.window)
        windows[start].append(Observation(raw_id, event, 1.0, [measurement]))
        truth_by_id[raw_id] = truth[entry.source, entry.event_id]

    for start in sorted(windows):
        state = build_state(windows[start], window_end(start, policy.window), policy)
        for row in state.assessments:
            reference = truth_by_id[row.raw_id]
            injected = "outlier" in reference.flags
            if injected:
                injected_ids.add(row.raw_id)
            if row.features.flags:
                flagged_ids.add(row.raw_id)
            expected = reference.measurements["water_level"]
            value = row.measurement["value"]
            recent = history[row.source_id]
            recent.append(value)
            points["monitoring_preserved"].append((value, expected, injected))
            points["moving_mean"].append((mean(recent), expected, injected))
            points["moving_median"].append((median(recent), expected, injected))

    true_positives = len(flagged_ids & injected_ids)
    observed = points["monitoring_preserved"]
    return {
        "scenario": config.model_dump(mode="json"),
        "manifest": manifest(plan).model_dump(mode="json"),
        "measured_points": len(observed),
        "expected_points": len(plan.truth),
        "clean_high_points": sum(
            expected >= HIGH_WATER_M and not injected for _, expected, injected in observed
        ),
        "below_threshold_points": sum(expected < HIGH_WATER_M for _, expected, _ in observed),
        "methods": {method: signal_metrics(values) for method, values in points.items()},
        "monitoring_outlier_flags": {
            "injected": len(injected_ids),
            "flagged": len(flagged_ids),
            "true_positives": true_positives,
            "precision": true_positives / len(flagged_ids) if flagged_ids else None,
            "recall": true_positives / len(injected_ids) if injected_ids else None,
            "f1": 2 * true_positives / (len(flagged_ids) + len(injected_ids))
            if flagged_ids or injected_ids
            else None,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare filters on synthetic water levels")
    parser.add_argument("--seeds", nargs="+", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if any(not 0 <= seed <= 2**53 - 1 for seed in args.seeds):
        parser.error("seeds must be between 0 and 2**53 - 1")

    policy = FusionPolicy()
    report = {
        "experiment": "monitoring-water-level-filters-v1",
        "experiment_script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "runtime": {
            "os": platform.system(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "monitoring_method": METHOD_VERSION,
        "policy": policy.model_dump(mode="json"),
        "baseline_samples": SMOOTHING_SAMPLES,
        "high_water_m": HIGH_WATER_M,
        "runs": [compare(seed, policy) for seed in args.seeds],
    }
    serialized = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
