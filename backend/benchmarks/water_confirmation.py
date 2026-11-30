import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from statistics import median
from typing import Literal

from app.monitoring.water_level import (
    Reading,
    Status,
    WaterStation,
    assess_water_level,
    context_bounds,
)

Condition = Literal[
    "on_time",
    "delayed_peer",
    "missing_peer",
    "missing_followup",
    "shared_channel",
    "false_peer_high",
]
CONDITIONS: tuple[Condition, ...] = (
    "on_time",
    "delayed_peer",
    "missing_peer",
    "missing_followup",
    "shared_channel",
    "false_peer_high",
)
START = datetime(2026, 1, 1, tzinfo=UTC)
PEAK_SECONDS = 120
HORIZON_SECONDS = 300
DEFAULT_SEEDS = tuple(range(10))


@dataclass(frozen=True)
class TimedReading:
    observed: Reading
    available_seconds: int


@dataclass(frozen=True)
class Trial:
    seed: int
    condition: Condition
    real_rise: bool
    initial_status: Status
    final_status: Status
    first_confirmation_seconds: int | None


def station_for(condition: Condition) -> WaterStation:
    return WaterStation(
        sources={"a": "sensor-a", "b": "sensor-a" if condition == "shared_channel" else "sensor-b"},
        high_m=2,
        minimum_m=0,
        maximum_m=10,
        agreement_m=0.15,
        jump_m=0.5,
        max_gap_seconds=90,
        peer_skew_seconds=15,
    )


def trial(seed: int, condition: Condition, real_rise: bool, station: WaterStation) -> Trial:
    rng = Random(seed)
    peer_at = PEAK_SECONDS + rng.randint(2, 12)
    normal_delay = rng.randint(0, 3)
    delayed = rng.randint(45, 75)
    peer_delay = delayed if condition == "delayed_peer" else normal_delay
    jitter_peer, jitter_first, jitter_second = [rng.uniform(-0.03, 0.03) for _ in range(3)]

    data = [(1, "a", 0, 1.0, 0), (2, "a", 60, 1.0, 0), (3, "a", PEAK_SECONDS, 2.5, 0)]
    if condition != "missing_followup":
        data.append((4, "a", 180, (2.5 if real_rise else 1.0) + jitter_first, 0))
    data.append((5, "a", 240, (2.55 if real_rise else 1.0) + jitter_second, 0))
    if condition not in {"missing_peer", "missing_followup"}:
        peer_level = (
            2.49 if real_rise or condition in {"shared_channel", "false_peer_high"} else 1.0
        )
        data.append((6, "b", peer_at, peer_level + jitter_peer, peer_delay))

    readings = [
        TimedReading(
            Reading(raw_id, source, START + timedelta(seconds=time), value, True),
            time + delay,
        )
        for raw_id, source, time, value, delay in data
    ]
    target = readings[2].observed
    first, last = context_bounds(target.at, station)
    checkpoints = sorted(
        {
            HORIZON_SECONDS,
            *(
                item.available_seconds
                for item in readings
                if item.available_seconds >= PEAK_SECONDS
            ),
        }
    )
    timeline = []
    for seconds in checkpoints:
        now = START + timedelta(seconds=seconds)
        available = [
            item.observed
            for item in readings
            if item.available_seconds <= seconds and first <= item.observed.at <= min(last, now)
        ]
        outcome = assess_water_level(target, "benchmark", station, available)
        assert outcome is not None
        timeline.append((seconds, outcome.status))

    confirmation = next(
        (seconds - PEAK_SECONDS for seconds, status in timeline if status == "corroborated_high"),
        None,
    )
    return Trial(seed, condition, real_rise, timeline[0][1], timeline[-1][1], confirmation)


def summarize(trials: list[Trial]) -> dict[str, object]:
    rises = [item for item in trials if item.real_rise]
    faults = [item for item in trials if not item.real_rise]
    delays = [
        item.first_confirmation_seconds
        for item in rises
        if item.first_confirmation_seconds is not None
    ]
    return {
        "pairs": len(rises),
        "real_confirmed": len(delays),
        "real_not_confirmed": len(rises) - len(delays),
        "median_confirmation_seconds": median(delays) if delays else None,
        "false_confirmed": sum(item.first_confirmation_seconds is not None for item in faults),
        "real_final_statuses": dict(sorted(Counter(item.final_status for item in rises).items())),
        "fault_final_statuses": dict(sorted(Counter(item.final_status for item in faults).items())),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay paired water-level readings")
    parser.add_argument("--seeds", nargs="+", type=int, default=DEFAULT_SEEDS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    conditions = {}
    for condition in CONDITIONS:
        station = station_for(condition)
        trials = [
            trial(seed, condition, rise, station) for seed in args.seeds for rise in (False, True)
        ]
        conditions[condition] = {
            "station": station.model_dump(mode="json"),
            **summarize(trials),
            "runs": [asdict(item) for item in trials],
        }
    report = {
        "experiment": "paired-water-confirmation-v1",
        "assessment_method": "water-level-quality-1.0",
        "seeds": list(args.seeds),
        "peak_seconds": PEAK_SECONDS,
        "horizon_seconds": HORIZON_SECONDS,
        "conditions": conditions,
    }
    serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(serialized, encoding="utf-8")
    else:
        print(serialized, end="")


if __name__ == "__main__":
    main()
