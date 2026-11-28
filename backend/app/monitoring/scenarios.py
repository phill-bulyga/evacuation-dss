import hashlib
import json
from datetime import UTC, datetime, timedelta
from random import Random
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, FiniteFloat, JsonValue, model_validator

from app.monitoring.schemas import Contract, Point, Polygon, Position

GENERATOR_VERSION = "monitoring-scenarios-1.0"
Kind = Literal["fire", "flood", "industrial", "normal"]
RunMode = Literal["accelerated", "realtime"]
Rate = Annotated[FiniteFloat, Field(ge=0, le=1)]
DEFAULT_CENTER: Position = (38.925, 47.221)


class ScenarioConfig(Contract):
    kind: Kind
    seed: Annotated[int, Field(ge=0, le=2**53 - 1)] = 1
    start: AwareDatetime = datetime(2026, 1, 1, tzinfo=UTC)
    center: Position = DEFAULT_CENTER
    stations: tuple[Position, ...] = Field(default=(), max_length=100)
    zone: Polygon | None = None
    sensor_count: Annotated[int, Field(ge=1, le=100)] = 3
    duration_seconds: Annotated[int, Field(ge=1, le=3600)] = 60
    frequency_hz: Annotated[FiniteFloat, Field(ge=0.1, le=10)] = 1
    intensity: Annotated[FiniteFloat, Field(gt=0, le=5)] = 1
    noise: Rate = 0.02
    missing: Rate = 0
    outliers: Rate = 0
    duplicates: Rate = 0
    conflicts: Rate = 0
    max_delay_seconds: Annotated[int, Field(ge=0, le=3600)] = 0

    @model_validator(mode="after")
    def bounded(self) -> Self:
        if self.start.year < 1900 or self.start.year > 9900:
            raise ValueError("Scenario start year must be between 1900 and 9900")
        if self.stations and len(self.stations) != self.sensor_count:
            raise ValueError("Supply one station position per sensor")
        if self.sample_count * self.sensor_count > 4000:
            raise ValueError("At most 4000 base sensor events per run")
        longitude, latitude = self.center
        if abs(longitude) > 179.9 or abs(latitude) > 89.9:
            raise ValueError("Scenario center must allow a local geometry around it")
        return self

    @property
    def sample_count(self) -> int:
        return max(1, int(self.duration_seconds * self.frequency_hz))


class SourceSpec(Contract):
    key: str
    modality: Literal["sensor", "geospatial", "telemetry", "report"]
    location: Point | None = None
    expected_parameters: tuple[str, ...] = ()


class ScheduledEvent(Contract):
    source: str
    event_id: str
    offset: float
    delivery: float
    payload: dict[str, JsonValue]
    flags: tuple[str, ...] = ()


class Truth(Contract):
    source: str
    event_id: str
    offset: float
    measurements: dict[str, float]
    flags: tuple[str, ...]


class ScenarioPlan(Contract):
    start: AwareDatetime
    sources: list[SourceSpec]
    zone: Polygon
    events: list[ScheduledEvent]
    truth: list[Truth]


class Manifest(Contract):
    generator_version: str = GENERATOR_VERSION
    content_sha256: str
    event_count: int
    truth_count: int


def area(center: Position, size: float) -> Polygon:
    x, y = center
    return Polygon(
        type="Polygon",
        coordinates=[
            [
                (x - size, y - size),
                (x + size, y - size),
                (x + size, y + size),
                (x - size, y + size),
                (x - size, y - size),
            ]
        ],
    )


def signals(kind: Kind, progress: float, intensity: float) -> dict[str, float]:
    rise = max(0.0, (progress - 0.2) / 0.8) * intensity
    if kind == "fire":
        return {"temperature": 23 + 180 * rise, "smoke": min(100, 2 + 70 * rise)}
    if kind == "flood":
        return {"water_level": 0.35 + 2.8 * rise}
    if kind == "industrial":
        return {"gas_concentration": 1 + 160 * rise, "temperature": 24 + 6 * rise}
    return {"temperature": 22 + 1.5 * (1 - abs(2 * progress - 1)), "smoke": 0.5}


UNITS = {"temperature": "degC", "smoke": "%", "water_level": "m", "gas_concentration": "ppm"}
LABELS = {
    "fire": "Синтетический пожар: проезд заблокирован",
    "flood": "Синтетическое наводнение: проезд ограничен",
    "industrial": "Синтетическая авария: доступ к объекту ограничен",
    "normal": "Синтетическое штатное наблюдение: проверка источника",
}


def generate(config: ScenarioConfig) -> ScenarioPlan:
    rng = Random(config.seed)
    sources: list[SourceSpec] = []
    events: list[ScheduledEvent] = []
    truth: list[Truth] = []
    for number in range(config.sensor_count):
        source = f"sensor-{number + 1}"
        if config.stations:
            position = config.stations[number]
        else:
            x, y = config.center
            position = (x + rng.uniform(-0.006, 0.006), y + rng.uniform(-0.006, 0.006))
        sources.append(
            SourceSpec(
                key=source,
                modality="sensor",
                location=Point(type="Point", coordinates=position),
                expected_parameters=tuple(signals(config.kind, 0, config.intensity)),
            )
        )
        for tick in range(config.sample_count):
            offset = tick / config.frequency_hz
            values = signals(config.kind, offset / config.duration_seconds, config.intensity)
            event_id = f"tick-{tick}"
            flags: list[str] = []
            outage = (
                config.kind == "normal"
                and number == 0
                and 0.40 <= offset / config.duration_seconds < 0.55
            )
            if outage or rng.random() < config.missing:
                flags.append("outage" if outage else "missing")
            else:
                outlier = rng.random() < config.outliers
                conflict = number == config.sensor_count - 1 and rng.random() < config.conflicts
                duplicate = rng.random() < config.duplicates
                if outlier:
                    flags.append("outlier")
                if conflict:
                    flags.append("conflicting_reading")
                if duplicate:
                    flags.append("duplicate")
                measurements: list[JsonValue] = [
                    {
                        "parameter": key,
                        "unit": UNITS[key],
                        "value": round(
                            value
                            + rng.uniform(-1, 1) * config.noise * max(1, value)
                            + (max(1, value) * 2 if outlier else 0)
                            + (max(1, value) * 0.5 if conflict else 0),
                            9,
                        ),
                    }
                    for key, value in values.items()
                ]
                delivery = round(offset + rng.uniform(0, config.max_delay_seconds), 6)
                entry = ScheduledEvent(
                    source=source,
                    event_id=event_id,
                    offset=offset,
                    delivery=delivery,
                    payload={"modality": "sensor", "measurements": measurements},
                    flags=tuple(flags),
                )
                events.append(entry)
                if duplicate:
                    events.append(entry.model_copy(update={"delivery": delivery + 0.01}))
            truth.append(
                Truth(
                    source=source,
                    event_id=event_id,
                    offset=offset,
                    measurements=values,
                    flags=tuple(flags),
                )
            )

    center = Point(type="Point", coordinates=config.center)
    sources.extend(
        [
            SourceSpec(key="geometry", modality="geospatial"),
            SourceSpec(key="transport", modality="telemetry"),
            SourceSpec(key="reports", modality="report", location=center),
        ]
    )
    offset = config.duration_seconds / 2
    status = {"fire": "closed", "flood": "restricted", "industrial": "restricted", "normal": "open"}
    category = {
        "fire": "fire_zone",
        "flood": "flood_extent",
        "industrial": "industrial_site",
        "normal": "infrastructure",
    }
    events.extend(
        [
            ScheduledEvent(
                source="geometry",
                event_id="geometry-1",
                offset=offset,
                delivery=offset,
                payload={
                    "modality": "geospatial",
                    "category": category[config.kind],
                    "object_id": "object-1",
                    "location": area(config.center, 0.003).model_dump(mode="json"),
                },
            ),
            ScheduledEvent(
                source="transport",
                event_id="telemetry-1",
                offset=offset,
                delivery=offset,
                payload={
                    "modality": "telemetry",
                    "object_id": "road-1",
                    "road_status": status[config.kind],
                    "location": center.model_dump(mode="json"),
                },
            ),
            ScheduledEvent(
                source="reports",
                event_id="report-1",
                offset=offset,
                delivery=offset,
                payload={
                    "modality": "report",
                    "message": LABELS[config.kind],
                    "category": config.kind,
                },
            ),
        ]
    )
    events.sort(key=lambda event: (event.delivery, event.source, event.event_id))
    return ScenarioPlan(
        start=config.start.astimezone(UTC),
        sources=sources,
        zone=config.zone or area(config.center, 0.01),
        events=events,
        truth=truth,
    )


def manifest(plan: ScenarioPlan) -> Manifest:
    canonical = json.dumps(
        plan.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return Manifest(
        content_sha256=hashlib.sha256(canonical.encode()).hexdigest(),
        event_count=len(plan.events),
        truth_count=len(plan.truth),
    )


def payload(entry: ScheduledEvent, run_id: str, config: ScenarioConfig) -> bytes:
    timestamp = config.start.astimezone(UTC) + timedelta(seconds=entry.offset)
    fields: dict[str, object] = {
        **entry.payload,
        "source_id": f"{run_id}:{entry.source}",
        "event_id": entry.event_id,
        "event_time": timestamp.isoformat(),
        "schema_version": "1.0",
        "metadata": {"synthetic": True, "run_id": run_id, "flags": list(entry.flags)},
    }
    return json.dumps(fields, ensure_ascii=False, allow_nan=False).encode()
