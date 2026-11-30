from datetime import UTC, datetime, timedelta
from itertools import groupby
from typing import Literal

from pydantic import Field

from app.monitoring.scenarios import DEFAULT_CENTER, area
from app.monitoring.schemas import Contract, Identifier, Point, Polygon
from app.monitoring.water_level import (
    Reading,
    WaterAssessment,
    WaterStation,
    assess_water_level,
    context_bounds,
)

ReplayKind = Literal["rise", "spike"]
START = datetime(2026, 1, 1, tzinfo=UTC)
PEAK_SECONDS = 120
SOURCES = ("primary", "peer")
STATION = WaterStation(
    sources={"primary": "instrument-a", "peer": "instrument-b"},
    high_m=2,
    minimum_m=0,
    maximum_m=10,
    agreement_m=0.15,
    jump_m=0.5,
    max_gap_seconds=90,
    peer_skew_seconds=15,
)


class ReplayStation(Contract):
    source_id: Identifier
    location: Point


class ReplayReading(Contract):
    id: int
    source_id: Identifier
    observed_seconds: int
    received_seconds: int
    level_m: float

    def observation(self) -> Reading:
        return Reading(
            self.id,
            self.source_id,
            START + timedelta(seconds=self.observed_seconds),
            self.level_m,
            within_profile=True,
        )


class ReplayFrame(Contract):
    elapsed_seconds: int
    received: list[ReplayReading]
    assessment: WaterAssessment | None = None


class WaterReplay(Contract):
    kind: ReplayKind
    high_m: float
    peak_id: int
    zone: Polygon
    stations: list[ReplayStation]
    frames: list[ReplayFrame] = Field(min_length=1)


def build_water_replay(kind: ReplayKind) -> WaterReplay:
    rise = kind == "rise"
    values = [
        ("primary", 0, 0, 1.0),
        ("peer", 0, 0, 1.0),
        ("primary", 60, 60, 1.0),
        ("peer", 60, 60, 1.0),
        ("primary", PEAK_SECONDS, PEAK_SECONDS, 2.5),
        ("primary", 180, 180, 2.51 if rise else 1.0),
        ("primary", 240, 240, 2.55 if rise else 1.02),
    ]
    if rise:
        values.append(("peer", 130, 185, 2.48))

    readings = [
        ReplayReading(
            id=index,
            source_id=source,
            observed_seconds=observed,
            received_seconds=received,
            level_m=level,
        )
        for index, (source, observed, received, level) in enumerate(values, 1)
    ]
    target = next(
        item.observation()
        for item in readings
        if item.source_id == "primary" and item.observed_seconds == PEAK_SECONDS
    )
    first, last = context_bounds(target.at, STATION)
    frames: list[ReplayFrame] = []
    delivered: list[Reading] = []
    for elapsed, batch in groupby(
        sorted(readings, key=lambda item: item.received_seconds),
        key=lambda item: item.received_seconds,
    ):
        received = list(batch)
        delivered.extend(item.observation() for item in received)
        assessment = None
        now = START + timedelta(seconds=elapsed)
        if target.at <= now:
            context = [item for item in delivered if first <= item.at <= min(last, now)]
            assessment = assess_water_level(target, "water-replay", STATION, context)
        frames.append(
            ReplayFrame(elapsed_seconds=elapsed, received=received, assessment=assessment)
        )

    x, y = DEFAULT_CENTER
    return WaterReplay(
        kind=kind,
        high_m=STATION.high_m,
        peak_id=target.raw_id,
        zone=area(DEFAULT_CENTER, 0.009),
        stations=[
            ReplayStation(source_id=source, location=Point(type="Point", coordinates=position))
            for source, position in zip(
                SOURCES, ((x - 0.004, y - 0.002), (x + 0.004, y + 0.003)), strict=True
            )
        ],
        frames=frames,
    )
