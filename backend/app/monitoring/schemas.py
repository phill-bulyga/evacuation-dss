from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    JsonValue,
    RootModel,
    StringConstraints,
    field_validator,
    model_validator,
)

Identifier = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")
]
Modality = Literal["sensor", "geospatial", "telemetry", "report"]
Position = tuple[
    Annotated[FiniteFloat, Field(ge=-180, le=180)],
    Annotated[FiniteFloat, Field(ge=-90, le=90)],
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Point(Contract):
    type: Literal["Point"]
    coordinates: Position


class LineString(Contract):
    type: Literal["LineString"]
    coordinates: Annotated[list[Position], Field(min_length=2, max_length=4096)]


Ring = Annotated[list[Position], Field(min_length=4, max_length=4096)]


class Polygon(Contract):
    type: Literal["Polygon"]
    coordinates: Annotated[list[Ring], Field(min_length=1, max_length=32)]

    @field_validator("coordinates")
    @classmethod
    def closed_rings(cls, rings: list[list[Position]]) -> list[list[Position]]:
        if any(ring[0] != ring[-1] or len(set(ring[:-1])) < 3 for ring in rings):
            raise ValueError("Polygon rings must be closed and have at least three vertices")
        return rings


Geometry = Annotated[Point | LineString | Polygon, Field(discriminator="type")]


class Measurement(Contract):
    parameter: Identifier
    value: Annotated[FiniteFloat, Field(strict=True)]
    unit: Annotated[str, StringConstraints(min_length=1, max_length=32)]


class Envelope(Contract):
    event_id: Identifier
    source_id: Identifier
    schema_version: Literal["1.0"]
    event_time: AwareDatetime
    location: Geometry | None = None
    metadata: dict[str, JsonValue] = Field(default_factory=dict)

    @field_validator("event_time")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        if value.year < 1900:
            raise ValueError("Monitoring dates must be in 1900 or later")
        return value.astimezone(UTC)


class SensorEvent(Envelope):
    modality: Literal["sensor"]
    measurements: Annotated[list[Measurement], Field(min_length=1, max_length=64)]

    @model_validator(mode="after")
    def unique_parameters(self) -> Self:
        if len({item.parameter for item in self.measurements}) != len(self.measurements):
            raise ValueError("Each parameter may appear only once")
        return self


class GeospatialEvent(Envelope):
    modality: Literal["geospatial"]
    location: Geometry
    object_id: Identifier
    category: Identifier


class TelemetryEvent(Envelope):
    modality: Literal["telemetry"]
    location: Point
    object_id: Identifier
    road_status: Literal["open", "restricted", "closed"] | None = None
    speed: Measurement | None = None


class ReportEvent(Envelope):
    modality: Literal["report"]
    category: Identifier
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


MonitoringEvent = Annotated[
    SensorEvent | GeospatialEvent | TelemetryEvent | ReportEvent, Field(discriminator="modality")
]


class EventDocument(RootModel[MonitoringEvent]):
    pass


def parse_event(value: object) -> MonitoringEvent:
    return EventDocument.model_validate(value).root


class ConnectionReference(Contract):
    type: Literal["rest", "mqtt"]
    connector_id: Identifier


class SourceCreate(Contract):
    source_id: Identifier
    connection_config: ConnectionReference | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    modality: Modality
    location: Point | None = None
    sampling_interval: Annotated[FiniteFloat, Field(gt=0)] | None = None
    reliability: Annotated[FiniteFloat, Field(ge=0, le=1)] = 1
    synthetic_dataset: Identifier | None = None
    expected_parameters: tuple[Identifier, ...] = Field(default=(), max_length=64)


class ZoneCreate(Contract):
    zone_id: Identifier
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    geometry: Polygon
