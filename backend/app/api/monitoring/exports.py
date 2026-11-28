import csv
import io
from datetime import datetime
from statistics import mean
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import AwareDatetime
from sqlalchemy import func, select

from app.api.dependencies import SessionDependency
from app.db.monitoring import EnvironmentState, ScenarioRun
from app.monitoring.schemas import Contract, Identifier
from app.monitoring.state_store import StateSnapshot
from app.monitoring.synchronization import utc
from app.monitoring.time_series import Method, SeriesPoint, generate_series

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


class SeriesExport(Contract):
    dataset: str
    zone_id: str
    policy_id: str | None
    method_version: str | None
    recovery: Method
    max_gap_seconds: int
    points: list[SeriesPoint]


class QualitySummary(Contract):
    dataset: str
    zones_sampled: int
    assessments: int
    mean_score: float | None
    scored: int
    flagged: int
    flags: dict[str, int]
    missing: int
    carried: int


@router.get("/quality/statistics")
def quality(
    session: SessionDependency,
    dataset: Annotated[str, Query(min_length=1, max_length=160)] = "live",
    zone_id: Identifier | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> QualitySummary:
    model = EnvironmentState
    score_rank = func.row_number().over(
        partition_by=model.zone_id, order_by=(model.window_end.desc(), model.id.desc())
    )
    ranked = select(model.id, score_rank.label("rank")).where(model.dataset == dataset)
    if zone_id is not None:
        ranked = ranked.where(model.zone_id == zone_id)
    rows = ranked.subquery()
    snapshots = session.execute(
        select(model.payload)
        .join(rows, model.id == rows.c.id)
        .where(rows.c.rank == 1)
        .order_by(model.window_end.desc(), model.id.desc())
        .limit(limit)
    )
    scores: list[float] = []
    flags: dict[str, int] = {}
    count = flagged = zones = missing = carried = 0
    for row in snapshots.mappings():
        zones += 1
        state = StateSnapshot.model_validate(row["payload"]).content
        for assessment in state.assessments:
            count += 1
            if assessment.quality.score is not None:
                scores.append(assessment.quality.score)
            flagged += bool(assessment.quality.flags)
            for flag in assessment.quality.flags:
                flags[flag] = flags.get(flag, 0) + 1
        missing += sum(item.status == "missing" for item in state.missing)
        carried += sum(item.status == "carried" for item in state.missing)
    return QualitySummary(
        dataset=dataset,
        zones_sampled=zones,
        assessments=count,
        scored=len(scores),
        mean_score=mean(scores) if scores else None,
        flagged=flagged,
        flags=flags,
        missing=missing,
        carried=carried,
    )


@router.get("/states/series/export", response_model=SeriesExport)
def export(
    session: SessionDependency,
    zone_id: Identifier,
    dataset: Annotated[str, Query(min_length=1, max_length=160)] = "live",
    policy_id: Annotated[str | None, Query(pattern="^[a-f0-9]{64}$")] = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    recovery: Method = "none",
    max_gap_seconds: Annotated[int, Query(ge=0, le=86_400)] = 0,
    format: Literal["json", "csv"] = "json",
) -> SeriesExport | Response:
    if start is not None and end is not None and start >= end:
        raise HTTPException(422, "Start must precede end")
    if recovery != "none" and max_gap_seconds == 0:
        raise HTTPException(422, "Recovery requires a positive max_gap_seconds")
    if recovery == "linear":
        run = session.get(ScenarioRun, dataset[4:]) if dataset.startswith("run:") else None
        if run is None or run.status != "completed":
            raise HTTPException(422, "Interpolation is only available for completed scenarios")
    model = EnvironmentState
    scope = [model.zone_id == zone_id, model.dataset == dataset]
    if start is not None:
        scope.append(model.window_start >= start)
    if end is not None:
        scope.append(model.window_start < end)
    if policy_id is None:
        policy_id = session.scalar(
            select(model.policy_id)
            .where(*scope)
            .order_by(model.window_start.desc(), model.id.desc())
            .limit(1)
        )
    states: dict[datetime, tuple[int, StateSnapshot]] = {}
    if policy_id is not None:
        rank = func.row_number().over(partition_by=model.window_start, order_by=model.id.desc())
        ranked = (
            select(model.id, rank.label("rank"))
            .where(*scope, model.policy_id == policy_id)
            .subquery()
        )
        rows = session.scalars(
            select(model)
            .join(ranked, model.id == ranked.c.id)
            .where(ranked.c.rank == 1)
            .order_by(model.window_start.desc())
            .limit(limit)
        )
        states = {
            utc(row.window_start): (row.id, StateSnapshot.model_validate(row.payload))
            for row in rows
        }
    method_version = states[max(states)][1].method_version if states else None
    result = SeriesExport(
        dataset=dataset,
        zone_id=zone_id,
        policy_id=policy_id,
        method_version=method_version,
        recovery=recovery,
        max_gap_seconds=max_gap_seconds,
        points=generate_series(states, recovery, max_gap_seconds, limit),
    )
    if format == "json":
        return result
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "dataset",
            "zone_id",
            "policy_id",
            "method_version",
            "recovery",
            "max_gap_seconds",
            "start",
            "end",
            "state_id",
            "parameter",
            "unit",
            "observed",
            "value",
            "status",
            "quality",
            "raw_ids",
            "reference_state_ids",
            "scale_version",
            "scaled_value",
        ]
    )
    for point in result.points:
        prefix = [
            cell if not cell.startswith(("=", "+", "-", "@")) else "'" + cell
            for cell in (dataset, zone_id)
        ]
        writer.writerow(
            [
                *prefix,
                result.policy_id,
                result.method_version,
                recovery,
                max_gap_seconds,
                point.start.isoformat(),
                point.end.isoformat(),
                point.state_id,
                point.parameter,
                point.unit,
                point.observed,
                point.value,
                point.status,
                point.quality,
                " ".join(map(str, point.raw_ids)),
                " ".join(map(str, point.reference_state_ids)),
                point.scaled.version if point.scaled else None,
                point.scaled.value if point.scaled else None,
            ]
        )
    return Response(
        "\ufeff" + output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="monitoring-series.csv"'},
    )
