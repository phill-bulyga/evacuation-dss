from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import groupby
from math import exp, fsum
from statistics import median_low
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from app.monitoring.features import CausalFeatures, FilterProfile, causal_features
from app.monitoring.preprocessing import NormalizedMeasurement
from app.monitoring.recovery import RecoveryPolicy, ScaledValue, ScaleProfile, scale_value
from app.monitoring.schemas import Contract, MonitoringEvent
from app.monitoring.synchronization import WindowPolicy
from app.monitoring.validation import PARAMETERS

METHOD_VERSION = "zone-fusion-1.1"
UnitInterval = Annotated[FiniteFloat, Field(ge=0, le=1)]
Operator = Literal["mean", "maximum", "latest"]


class QualityWeights(Contract):
    reliability: UnitInterval = 0.25
    completeness: UnitInterval = 0.15
    freshness: UnitInterval = 0.25
    validity: UnitInterval = 0.20
    consistency: UnitInterval = 0.15

    @model_validator(mode="after")
    def normalized(self) -> Self:
        if abs(sum(self.model_dump().values()) - 1) > 1e-9:
            raise ValueError("Quality weights must sum to one")
        return self


class ParameterProfile(Contract):
    freshness_decay: Annotated[FiniteFloat, Field(ge=0)] = 0.003
    tolerance: Annotated[FiniteFloat, Field(gt=0)] = 1
    operator: Operator = "mean"
    filtering: FilterProfile = FilterProfile()
    scale: ScaleProfile | None = None
    recovery: RecoveryPolicy = RecoveryPolicy()


class FusionPolicy(Contract):
    window: WindowPolicy = WindowPolicy()
    weights: QualityWeights = QualityWeights()
    profiles: dict[str, ParameterProfile] = Field(default_factory=dict)

    @model_validator(mode="after")
    def known_parameters(self) -> Self:
        if unknown := self.profiles.keys() - PARAMETERS.keys():
            raise ValueError(f"Unknown parameter profiles: {sorted(unknown)}")
        return self


class Assessment(Contract):
    reliability: float
    completeness: float | None
    freshness: float
    validity: float
    consistency: float | None
    available: dict[str, bool]
    score: float | None
    assessed_at: datetime
    flags: list[str]


class AssessedMeasurement(Contract):
    raw_id: int
    source_id: str
    measurement: NormalizedMeasurement
    quality: Assessment
    features: CausalFeatures
    scaled: ScaledValue | None = None


class ParameterState(Contract):
    unit: str
    operator: Operator
    value: float | None
    available: bool
    minimum: float | None = None
    maximum: float | None = None
    quality: float | None = None
    source_ids: list[str] = Field(default_factory=list)
    raw_ids: list[int] = Field(default_factory=list)
    flagged_raw_ids: list[int] = Field(default_factory=list)


class WindowEvent(Contract):
    raw_id: int
    event: MonitoringEvent


class MissingMeasurement(Contract):
    raw_id: int
    source_id: str
    at: datetime
    parameter: str
    unit: str
    status: Literal["missing", "carried"]
    value: float | None = None
    reference_raw_id: int | None = None
    scaled: ScaledValue | None = None


class StateContent(Contract):
    parameters: dict[str, ParameterState]
    events: list[WindowEvent]
    assessments: list[AssessedMeasurement]
    missing: list[MissingMeasurement] = Field(default_factory=list)


@dataclass(frozen=True)
class Observation:
    raw_id: int
    event: MonitoringEvent
    reliability: float
    measurements: list[NormalizedMeasurement]
    completeness: float | None = None
    expected_parameters: tuple[str, ...] = ()


def weighted_mean(items: list[tuple[float, float]]) -> float | None:
    total = fsum(weight for _, weight in items)
    if not total:
        return None
    scale = max(abs(value) for value, weight in items if weight > 0)
    if not scale:
        return 0.0
    fraction = fsum(value / scale * (weight / total) for value, weight in items if weight > 0)
    return max(-1.0, min(1.0, fraction)) * scale


def assess(
    item: Observation,
    measurement: NormalizedMeasurement,
    at: datetime,
    reference: float | None,
    profile: ParameterProfile,
    weights: QualityWeights,
    features: CausalFeatures,
) -> Assessment:
    age = max(0, (at - item.event.event_time).total_seconds())
    distance = None if reference is None else abs(measurement["value"] - reference)
    consistency = None if distance is None else exp(-distance / profile.tolerance)
    flags = [*measurement["flags"], *features.flags]
    if distance is not None and distance > profile.tolerance:
        flags.append("disagreement")
    freshness = exp(-profile.freshness_decay * age)
    validity = 0.0 if measurement["flags"] else 1.0
    values = {
        "reliability": item.reliability,
        "completeness": item.completeness,
        "freshness": freshness,
        "validity": validity,
        "consistency": consistency,
    }
    configured = weights.model_dump()
    score = weighted_mean(
        [(value, configured[key]) for key, value in values.items() if value is not None]
    )
    return Assessment(
        reliability=item.reliability,
        completeness=item.completeness,
        freshness=freshness,
        validity=validity,
        consistency=consistency,
        available={key: value is not None for key, value in values.items()},
        score=score,
        assessed_at=at,
        flags=flags,
    )


def summarize(rows: list[AssessedMeasurement], unit: str, operator: Operator) -> ParameterState:
    by_source: dict[str, list[AssessedMeasurement]] = defaultdict(list)
    for row in rows:
        by_source[row.source_id].append(row)
    contributions: list[tuple[float, float]] = []
    latest: tuple[int, float] | None = None
    order = {row.raw_id: index for index, row in enumerate(rows)}
    for items in by_source.values():
        weighted = [
            (item.measurement["value"], score)
            for item in items
            if (score := item.quality.score) is not None
        ]
        positive = [item for item in items if (item.quality.score or 0) > 0]
        if not positive:
            continue
        weight = fsum(score for _, score in weighted) / len(weighted)
        if operator == "mean":
            value = weighted_mean(weighted)
            assert value is not None
        elif operator == "maximum":
            value = max(item.measurement["value"] for item in positive)
        else:
            last = positive[-1]
            value = last.measurement["value"]
            key = order[last.raw_id]
            if latest is None or key > latest[0]:
                latest = (key, value)
        contributions.append((value, weight))

    value = None
    if contributions:
        if operator == "maximum":
            value = max(item for item, _ in contributions)
        elif latest is not None:
            value = latest[1]
        else:
            value = weighted_mean(contributions)
    return ParameterState(
        unit=unit,
        operator=operator,
        value=value,
        available=value is not None,
        minimum=min((row.measurement["value"] for row in rows), default=None),
        maximum=max((row.measurement["value"] for row in rows), default=None),
        quality=fsum(weight for _, weight in contributions) / len(by_source) if by_source else None,
        source_ids=sorted(by_source),
        raw_ids=[row.raw_id for row in rows],
        flagged_raw_ids=[row.raw_id for row in rows if row.quality.flags],
    )


def recover_expected(
    ordered: list[Observation],
    policy: FusionPolicy,
) -> list[MissingMeasurement]:
    history: dict[tuple[str, str], tuple[datetime, int, float]] = {}
    missing: list[MissingMeasurement] = []
    for at, group in groupby(ordered, key=lambda item: item.event.event_time):
        same_time: dict[tuple[str, str], tuple[datetime, int, float]] = {}
        for item in group:
            found = {row["parameter"]: row for row in item.measurements}
            for parameter in sorted(set(item.expected_parameters) - found.keys()):
                if parameter not in PARAMETERS:
                    continue
                profile = policy.profiles.get(parameter, ParameterProfile())
                previous = history.get((item.event.source_id, parameter))
                age = timedelta(seconds=profile.recovery.carry_max_age_seconds)
                can_carry = previous is not None and at - previous[0] <= age
                value = previous[2] if can_carry and previous is not None else None
                missing.append(
                    MissingMeasurement(
                        raw_id=item.raw_id,
                        source_id=item.event.source_id,
                        at=at,
                        parameter=parameter,
                        unit=PARAMETERS[parameter].unit,
                        status="carried" if can_carry else "missing",
                        value=value,
                        reference_raw_id=previous[1] if can_carry and previous else None,
                        scaled=scale_value(value, profile.scale) if value is not None else None,
                    )
                )
            for name, measurement in found.items():
                if not measurement["flags"]:
                    same_time[(item.event.source_id, name)] = (
                        at,
                        item.raw_id,
                        measurement["value"],
                    )
        history.update(same_time)
    return missing


def build_state(
    observations: list[Observation], at: datetime, policy: FusionPolicy
) -> StateContent:
    ordered = sorted(
        observations,
        key=lambda item: (item.event.event_time, item.event.source_id, item.event.event_id),
    )
    measurements: dict[str, list[tuple[Observation, NormalizedMeasurement]]] = defaultdict(list)
    for item in ordered:
        for measurement in item.measurements:
            measurements[measurement["parameter"]].append((item, measurement))
    parameters: dict[str, ParameterState] = {}
    assessments: list[AssessedMeasurement] = []
    for key, definition in sorted(PARAMETERS.items()):
        profile = policy.profiles.get(key, ParameterProfile())
        raw = measurements[key]
        # Compare only distinct sources at exactly the same point and event time.
        peers: dict[tuple[object, ...], dict[str, float]] = defaultdict(dict)
        for item, measurement in raw:
            location = item.event.location
            if location is not None and location.type == "Point":
                peers[(item.event.event_time, location.coordinates)][item.event.source_id] = (
                    measurement["value"]
                )
        rows: list[AssessedMeasurement] = []
        history: dict[str, deque[tuple[datetime, float]]] = {}
        history_size = profile.filtering.history_size
        for item, measurement in raw:
            recent = history.get(item.event.source_id)
            if recent is None:
                recent = deque(maxlen=history_size)
                history[item.event.source_id] = recent
            features = causal_features(
                [past for time, past in recent if time < item.event.event_time],
                measurement["value"],
                profile.filtering,
            )
            recent.append((item.event.event_time, measurement["value"]))
            location = item.event.location
            comparable = (
                peers[(item.event.event_time, location.coordinates)]
                if location is not None and location.type == "Point"
                else {}
            )
            others = [v for source, v in comparable.items() if source != item.event.source_id]
            reference = median_low(others) if others else None
            rows.append(
                AssessedMeasurement(
                    raw_id=item.raw_id,
                    source_id=item.event.source_id,
                    measurement=measurement,
                    quality=assess(
                        item, measurement, at, reference, profile, policy.weights, features
                    ),
                    features=features,
                    scaled=scale_value(measurement["value"], profile.scale),
                )
            )
        assessments.extend(rows)
        parameters[key] = summarize(rows, definition.unit, profile.operator)
    return StateContent(
        parameters=parameters,
        assessments=assessments,
        missing=recover_expected(ordered, policy),
        events=[WindowEvent(raw_id=item.raw_id, event=item.event) for item in ordered],
    )
