from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models import Base


class MonitoringSource(Base):
    __tablename__ = "monitoring_sources"

    source_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("monitoring_scenario_runs.id"))
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RawEvent(Base):
    __tablename__ = "monitoring_raw_events"
    __table_args__ = (UniqueConstraint("source_id", "event_id", name="uq_monitoring_event"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("monitoring_sources.source_id"), index=True)
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("monitoring_scenario_runs.id"), index=True
    )
    source_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    logical_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    import_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_imports.id"), index=True)
    event_id: Mapped[str] = mapped_column(String(128))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    original: Mapped[bytes] = mapped_column(LargeBinary)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class RejectedEvent(Base):
    __tablename__ = "monitoring_rejected_events"

    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("monitoring_scenario_runs.id"), index=True
    )
    import_id: Mapped[int | None] = mapped_column(ForeignKey("monitoring_imports.id"), index=True)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    original: Mapped[bytes] = mapped_column(LargeBinary)
    reason: Mapped[str] = mapped_column(Text)


class ProcessingJob(Base):
    __tablename__ = "monitoring_outbox"

    raw_id: Mapped[int] = mapped_column(ForeignKey("monitoring_raw_events.id"), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingError(Base):
    __tablename__ = "monitoring_processing_errors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_id: Mapped[int] = mapped_column(ForeignKey("monitoring_raw_events.id"), index=True)
    attempt: Mapped[int] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error_type: Mapped[str] = mapped_column(String(128))
    terminal: Mapped[bool] = mapped_column(Boolean)


class ProcessedEvent(Base):
    __tablename__ = "monitoring_processed_events"

    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    raw_id: Mapped[int] = mapped_column(ForeignKey("monitoring_raw_events.id"), primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    method_version: Mapped[str] = mapped_column(String(32))


class MonitoringZone(Base):
    __tablename__ = "monitoring_zones"

    zone_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("monitoring_scenario_runs.id"), index=True
    )
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)


class EnvironmentState(Base):
    __tablename__ = "monitoring_environment_states"
    __table_args__ = (
        UniqueConstraint(
            "zone_id",
            "dataset",
            "window_start",
            "policy_id",
            "revision",
            name="uq_monitoring_state_revision",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("monitoring_zones.zone_id"))
    dataset: Mapped[str] = mapped_column(String(160))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    policy_id: Mapped[str] = mapped_column(String(64))
    revision: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class WindowMembership(Base):
    __tablename__ = "monitoring_window_membership"

    zone_id: Mapped[str] = mapped_column(ForeignKey("monitoring_zones.zone_id"), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(160), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    raw_id: Mapped[int] = mapped_column(ForeignKey("monitoring_raw_events.id"), primary_key=True)


class MonitoringScenario(Base):
    __tablename__ = "monitoring_scenarios"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON)


class ScenarioRun(Base):
    __tablename__ = "monitoring_scenario_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scenario_id: Mapped[str] = mapped_column(ForeignKey("monitoring_scenarios.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(24), index=True)
    mode: Mapped[str] = mapped_column(String(16))
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON)
    plan: Mapped[dict[str, Any]] = mapped_column(JSON)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)
    fusion_policy: Mapped[dict[str, Any]] = mapped_column(JSON)


class MonitoringImport(Base):
    __tablename__ = "monitoring_imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    format: Mapped[str] = mapped_column(String(16))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    original: Mapped[bytes] = mapped_column(LargeBinary)


class SourceRuntime(Base):
    __tablename__ = "monitoring_source_runtime"

    source_id: Mapped[str] = mapped_column(
        ForeignKey("monitoring_sources.source_id"), primary_key=True
    )
    last_contact_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_valid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)


class MonitoringSession(Base):
    __tablename__ = "monitoring_sessions"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user: Mapped[str] = mapped_column(String(128))
    credential_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
