from math import fsum
from statistics import median, quantiles
from typing import Annotated

from pydantic import Field, FiniteFloat

from app.monitoring.schemas import Contract


class FilterProfile(Contract):
    history_size: Annotated[int, Field(ge=1, le=1000)] = 10
    mad_threshold: Annotated[FiniteFloat, Field(gt=0)] = 3.5
    iqr_multiplier: Annotated[FiniteFloat, Field(gt=0)] = 1.5


class CausalFeatures(Contract):
    samples: int
    mean: float | None
    median: float | None
    flags: list[str]


def causal_features(history: list[float], current: float, profile: FilterProfile) -> CausalFeatures:
    if not history:
        return CausalFeatures(samples=0, mean=None, median=None, flags=[])
    scale = max(max(map(abs, history)), abs(current)) or 1.0
    scaled = [item / scale for item in history]
    center = median(scaled)
    flags: list[str] = []
    if len(scaled) >= 4:
        value = current / scale
        mad = median(abs(item - center) for item in scaled)
        # A constant or numerically indistinguishable baseline has no estimated dispersion.
        if mad > 0 and abs(value - center) > profile.mad_threshold * 1.4826 * mad:
            flags.append("mad_outlier")
        low, _, high = quantiles(scaled, n=4, method="inclusive")
        spread = high - low
        if spread > 0 and (
            value < low - profile.iqr_multiplier * spread
            or value > high + profile.iqr_multiplier * spread
        ):
            flags.append("iqr_outlier")
    count = len(scaled)
    return CausalFeatures(
        samples=count,
        mean=fsum(item / count for item in scaled) * scale,
        median=center * scale,
        flags=flags,
    )
