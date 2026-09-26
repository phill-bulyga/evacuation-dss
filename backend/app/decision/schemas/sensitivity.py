from typing import Annotated

from pydantic import Field, model_validator

from app.decision.schemas.models import DecisionConfiguration, StrictModel

TrustFraction = Annotated[float, Field(ge=0, le=0.5)]
ConsensusFraction = Annotated[float, Field(ge=0, le=0.3)]
GroupingThreshold = Annotated[float, Field(ge=0, le=1)]


class SensitivityRequest(StrictModel):
    trust_weight_fractions: list[TrustFraction] | None = None
    consensus_weight_fractions: list[ConsensusFraction] | None = None
    grouping_thresholds: list[GroupingThreshold] | None = None

    @model_validator(mode="after")
    def bounded_grid(self) -> "SensitivityRequest":
        sizes = [
            len(values) if values is not None else 1
            for values in (
                self.trust_weight_fractions,
                self.consensus_weight_fractions,
                self.grouping_thresholds,
            )
        ]
        if 0 in sizes or sizes[0] * sizes[1] * sizes[2] > 24:
            raise ValueError("Sensitivity grid must contain between 1 and 24 cases")
        return self


class SensitivityCase(StrictModel):
    configuration: DecisionConfiguration
    ranking: list[str]
    leader_id: str
    leader_changed: bool
    scores: dict[str, float]


class SensitivityReport(StrictModel):
    run_id: str
    baseline_leader_id: str
    cases: list[SensitivityCase]
    leader_counts: dict[str, int]
    leader_stable: bool
