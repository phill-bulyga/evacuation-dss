from math import isfinite
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from app.monitoring.schemas import Contract, Identifier


class ScaleProfile(Contract):
    version: Identifier
    method: Literal["min-max", "z-score"]
    # Min/max or mean/standard deviation, in canonical units.
    first: FiniteFloat
    second: FiniteFloat

    @model_validator(mode="after")
    def validate_bounds(self) -> Self:
        if self.method == "min-max" and self.second <= self.first:
            raise ValueError("min-max requires max > min")
        if self.method == "z-score" and self.second <= 0:
            raise ValueError("z-score requires positive standard deviation")
        return self

    def apply(self, value: float) -> float | None:
        # Scaling by a common magnitude avoids overflow when subtracting finite values.
        scale = max(abs(value), abs(self.first), abs(self.second)) or 1.0
        first = self.first / scale
        denominator = self.second / scale
        if self.method == "min-max":
            denominator -= first
        if not denominator:
            return None
        result = (value / scale - first) / denominator
        return result if isfinite(result) else None


class ScaledValue(Contract):
    version: str
    method: Literal["min-max", "z-score"]
    value: float | None


def scale_value(value: float, profile: ScaleProfile | None) -> ScaledValue | None:
    if profile is None:
        return None
    return ScaledValue(version=profile.version, method=profile.method, value=profile.apply(value))


class RecoveryPolicy(Contract):
    carry_max_age_seconds: Annotated[int, Field(ge=0, le=86_400)] = 0
