from bisect import bisect_left
from datetime import datetime, timedelta
from typing import Literal

from app.monitoring.recovery import ScaledValue, scale_value
from app.monitoring.schemas import Contract
from app.monitoring.state_store import StateSnapshot
from app.monitoring.validation import PARAMETERS

Method = Literal["none", "carry", "linear"]


class SeriesPoint(Contract):
    start: datetime
    end: datetime
    state_id: int | None
    parameter: str
    unit: str
    observed: float | None
    value: float | None
    status: Literal["observed", "missing", "carried", "interpolated"]
    quality: float | None
    raw_ids: list[int]
    reference_state_ids: list[int]
    scaled: ScaledValue | None


def generate_series(
    states: dict[datetime, tuple[int, StateSnapshot]],
    method: Method,
    max_gap_seconds: int,
    limit: int,
) -> list[SeriesPoint]:
    if not states:
        return []
    first, last = min(states), max(states)
    fusion = states[last][1].config
    window = fusion.window
    step = timedelta(seconds=window.step_seconds)
    duration = timedelta(seconds=window.duration_seconds)
    first = max(first, last - (limit - 1) * step)
    count = (last - first) // step + 1
    rows: list[SeriesPoint] = []
    for name, definition in sorted(PARAMETERS.items()):
        observed = {
            time: (state_id, item)
            for time, (state_id, snapshot) in states.items()
            if (item := snapshot.content.parameters.get(name)) is not None
            and item.value is not None
        }
        timestamps = sorted(observed)
        profile = fusion.profiles.get(name)
        for index in range(count):
            time = first + index * step
            stored = states.get(time)
            reference = observed.get(time)
            quality = reference[1].quality if reference else None
            raw_ids = reference[1].raw_ids if reference else []
            value = reference[1].value if reference else None
            original = value
            references: list[int] = []
            status: Literal["observed", "missing", "carried", "interpolated"]
            status = "observed" if value is not None else "missing"
            if value is None and method != "none":
                position = bisect_left(timestamps, time)
                left = timestamps[position - 1] if position else None
                right = timestamps[position] if position < len(timestamps) else None
                if left is not None and method == "carry":
                    if (time - left).total_seconds() <= max_gap_seconds:
                        state_id, parameter = observed[left]
                        value = parameter.value
                        references = [state_id]
                        status = "carried"
                elif left is not None and right is not None and method == "linear":
                    span = (right - left).total_seconds()
                    if span <= max_gap_seconds:
                        left_id, left_item = observed[left]
                        right_id, right_item = observed[right]
                        assert left_item.value is not None and right_item.value is not None
                        fraction = (time - left).total_seconds() / span
                        # Convex combination avoids subtracting extreme physical observations.
                        value = (1 - fraction) * left_item.value + fraction * right_item.value
                        references = [left_id, right_id]
                        status = "interpolated"
            rows.append(
                SeriesPoint(
                    start=time,
                    end=time + duration,
                    state_id=stored[0] if stored else None,
                    parameter=name,
                    unit=definition.unit,
                    observed=original,
                    value=value,
                    status=status,
                    quality=quality,
                    raw_ids=raw_ids,
                    reference_state_ids=references,
                    scaled=scale_value(value, profile.scale)
                    if profile and value is not None
                    else None,
                )
            )
    return sorted(rows, key=lambda row: (row.start, row.parameter))
