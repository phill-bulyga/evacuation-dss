from typing_extensions import TypedDict

from app.monitoring.schemas import Measurement
from app.monitoring.validation import PARAMETERS


class NormalizedMeasurement(TypedDict):
    parameter: str
    value: float
    unit: str
    original_value: float
    original_unit: str
    flags: list[str]


def normalize(measurement: Measurement) -> NormalizedMeasurement:
    parameter = PARAMETERS[measurement.parameter]
    scale, offset = parameter.conversions.get(measurement.unit, (1.0, 0.0))
    value = measurement.value * scale + offset
    flags = [] if parameter.minimum <= value <= parameter.maximum else ["outside_profile_range"]
    return NormalizedMeasurement(
        parameter=measurement.parameter,
        value=value,
        unit=parameter.unit,
        original_value=measurement.value,
        original_unit=measurement.unit,
        flags=flags,
    )
