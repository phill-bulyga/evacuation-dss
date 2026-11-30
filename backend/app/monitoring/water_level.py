from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from app.monitoring.schemas import Contract, Identifier

Status = Literal[
    "unconfirmed_high",
    "corroborated_high",
    "conflicting_readings",
    "persistent_single_source",
    "isolated_possible_fault",
    "outside_range",
    "ambiguous_timestamp",
    "context_limit",
]
Metres = Annotated[FiniteFloat, Field(ge=0, le=100)]
PositiveMetres = Annotated[FiniteFloat, Field(gt=0, le=100)]


class WaterStation(Contract):
    sources: Annotated[dict[Identifier, Identifier], Field(min_length=1, max_length=32)]
    high_m: Metres
    minimum_m: Metres
    maximum_m: Metres
    agreement_m: PositiveMetres
    jump_m: PositiveMetres
    max_gap_seconds: Annotated[int, Field(ge=1, le=3600)]
    peer_skew_seconds: Annotated[int, Field(ge=0, le=3600)]

    @model_validator(mode="after")
    def ordered_range(self) -> Self:
        if not self.minimum_m < self.high_m <= self.maximum_m:
            raise ValueError("The high threshold must be above the minimum and within range")
        return self


@dataclass(frozen=True)
class Reading:
    raw_id: int
    source_id: str
    at: datetime
    value_m: float
    within_profile: bool


class WaterAssessment(Contract):
    method_version: Literal["water-level-quality-1.0"] = "water-level-quality-1.0"
    station_id: Identifier
    status: Status
    value_m: float
    high_m: float
    evidence_raw_ids: list[int] = Field(default_factory=list)


def context_bounds(at: datetime, station: WaterStation) -> tuple[datetime, datetime]:
    before = timedelta(seconds=max(station.peer_skew_seconds, station.max_gap_seconds))
    after = timedelta(seconds=max(station.peer_skew_seconds, 2 * station.max_gap_seconds))
    return at - before, at + after


def within_range(reading: Reading, station: WaterStation) -> bool:
    return reading.within_profile and station.minimum_m <= reading.value_m <= station.maximum_m


def assess_water_level(
    reading: Reading,
    station_id: str,
    station: WaterStation,
    context: list[Reading],
    *,
    truncated: bool = False,
) -> WaterAssessment | None:
    def result(status: Status, *ids: int) -> WaterAssessment:
        return WaterAssessment(
            station_id=station_id,
            status=status,
            value_m=reading.value_m,
            high_m=station.high_m,
            evidence_raw_ids=list(ids),
        )

    if not within_range(reading, station):
        return result("outside_range")
    if reading.value_m < station.high_m:
        return None
    if truncated:
        return result("context_limit")

    counts = Counter((sample.source_id, sample.at) for sample in context)
    if counts[reading.source_id, reading.at] > 1:
        return result("ambiguous_timestamp")

    peers: dict[str, Reading] = {}
    same_source: list[Reading] = []
    for sample in context:
        if sample.source_id == reading.source_id:
            same_source.append(sample)
            continue
        if station.sources[sample.source_id] == station.sources[reading.source_id]:
            continue
        skew = abs((sample.at - reading.at).total_seconds())
        if skew <= station.peer_skew_seconds:
            prior = peers.get(sample.source_id)
            if prior is None or (skew, sample.at, sample.raw_id) < (
                abs((prior.at - reading.at).total_seconds()),
                prior.at,
                prior.raw_id,
            ):
                peers[sample.source_id] = sample

    corroborating: list[int] = []
    conflicting: list[int] = []
    for sample in peers.values():
        if counts[sample.source_id, sample.at] != 1 or not within_range(sample, station):
            continue
        if abs(sample.value_m - reading.value_m) > station.agreement_m:
            conflicting.append(sample.raw_id)
        elif sample.value_m >= station.high_m:
            corroborating.append(sample.raw_id)

    if conflicting:
        return result("conflicting_readings", *sorted(corroborating + conflicting))
    if corroborating:
        return result("corroborated_high", *sorted(corroborating))

    before = [sample for sample in same_source if sample.at < reading.at]
    after = sorted(
        (sample for sample in same_source if sample.at > reading.at),
        key=lambda sample: (sample.at, sample.raw_id),
    )[:2]
    if len(after) != 2:
        return result("unconfirmed_high")

    first, second = after
    continuous = (
        0 < (first.at - reading.at).total_seconds() <= station.max_gap_seconds
        and 0 < (second.at - first.at).total_seconds() <= station.max_gap_seconds
        and all(
            counts[sample.source_id, sample.at] == 1 and within_range(sample, station)
            for sample in after
        )
    )
    if not continuous:
        return result("unconfirmed_high")
    if all(sample.value_m >= station.high_m for sample in after):
        return result("persistent_single_source", first.raw_id, second.raw_id)

    previous = max(before, key=lambda sample: (sample.at, sample.raw_id), default=None)
    if (
        previous is not None
        and counts[previous.source_id, previous.at] == 1
        and within_range(previous, station)
        and (reading.at - previous.at).total_seconds() <= station.max_gap_seconds
        and previous.value_m < station.high_m
        and reading.value_m - previous.value_m >= station.jump_m
        and all(
            sample.value_m < station.high_m
            and abs(sample.value_m - previous.value_m) <= station.agreement_m
            for sample in after
        )
    ):
        return result("isolated_possible_fault", previous.raw_id, first.raw_id, second.raw_id)
    return result("unconfirmed_high")
