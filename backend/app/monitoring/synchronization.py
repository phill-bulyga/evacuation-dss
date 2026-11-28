from datetime import UTC, datetime, timedelta
from typing import Annotated, Self

from pydantic import Field, model_validator

from app.monitoring.schemas import Contract

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class WindowPolicy(Contract):
    duration_seconds: Annotated[int, Field(gt=0, le=86400)] = 60
    step_seconds: Annotated[int, Field(gt=0, le=86400)] = 60
    lateness_seconds: Annotated[int, Field(ge=0, le=86400)] = 120

    @model_validator(mode="after")
    def validate_overlap(self) -> Self:
        if self.step_seconds > self.duration_seconds:
            raise ValueError("Window step must not exceed its duration")
        if self.duration_seconds > 64 * self.step_seconds:
            raise ValueError("A single event may belong to at most 64 windows")
        return self


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def window_starts(occurred: datetime, policy: WindowPolicy) -> list[datetime]:
    index = (occurred - EPOCH) // timedelta(seconds=policy.step_seconds)
    end_offset = 1 + (policy.duration_seconds - 1) // policy.step_seconds
    starts = [
        EPOCH + timedelta(seconds=slot * policy.step_seconds)
        for slot in range(index - end_offset + 1, index + 1)
    ]
    return [start for start in starts if occurred < window_end(start, policy)]


def window_end(start: datetime, policy: WindowPolicy) -> datetime:
    return start + timedelta(seconds=policy.duration_seconds)


def window_closed(end: datetime, observed_at: datetime, policy: WindowPolicy) -> bool:
    return observed_at >= end + timedelta(seconds=policy.lateness_seconds)
