from dataclasses import dataclass

from app.monitoring.schemas import Measurement, MonitoringEvent, SensorEvent, TelemetryEvent


@dataclass(frozen=True)
class Parameter:
    unit: str
    minimum: float
    maximum: float
    conversions: dict[str, tuple[float, float]]


PARAMETERS = {
    "temperature": Parameter("degC", -100, 1200, {"K": (1, -273.15)}),
    "smoke": Parameter("%", 0, 100, {}),
    "water_level": Parameter("m", 0, 100, {"cm": (0.01, 0)}),
    "gas_concentration": Parameter("ppm", 0, 1_000_000, {}),
    "speed": Parameter("m/s", 0, 120, {"km/h": (1 / 3.6, 0)}),
}


def measurements(event: MonitoringEvent) -> list[Measurement]:
    if isinstance(event, SensorEvent):
        return event.measurements
    if isinstance(event, TelemetryEvent) and event.speed is not None:
        return [event.speed]
    return []


def validate_units(event: MonitoringEvent) -> None:
    for value in measurements(event):
        parameter = PARAMETERS.get(value.parameter)
        if parameter is None or value.unit not in (parameter.unit, *parameter.conversions):
            raise ValueError(f"Unsupported parameter or unit: {value.parameter}/{value.unit}")
        if isinstance(event, TelemetryEvent) and value.parameter != "speed":
            raise ValueError("Telemetry speed must use the speed parameter")
