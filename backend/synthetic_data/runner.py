import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from app.decision import GroupDecisionService
from app.decision.domain.exceptions import DecisionError, ValidationError
from app.decision.schemas.models import GroupDecisionRequest
from app.decision.services.validation import inspect_request
from synthetic_data.generate import PATTERNS, TOPOLOGIES, build_request, invalid_record

Kind = Literal["valid", "invalid"]
Mode = Literal["dataset", "generated"]


class SuiteOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Mode = "dataset"
    offset: int = Field(default=0, ge=0, le=299)
    count: int = Field(default=20, ge=1, le=50)
    seed: int = Field(default=20260926, ge=0, le=2**32 - 1)
    expert_count: int = Field(default=10, ge=1, le=50)
    alternative_count: int = Field(default=3, ge=1, le=10)


class CaseOutcome(BaseModel):
    id: str
    kind: Kind
    passed: bool
    checks: list[str]
    error: str | None = None


class SuiteOutcome(BaseModel):
    mode: Mode
    checked: int
    passed: int
    failed: int
    results: list[CaseOutcome]


def dataset_directory() -> Path:
    configured = os.environ.get("SYNTHETIC_DATASET_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "datasets" / "synthetic" / "v1"


def dataset_manifest() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((dataset_directory() / "manifest.json").read_text()))


def dataset_cases(offset: int, count: int) -> list[dict[str, Any]]:
    manifest = dataset_manifest()
    path = dataset_directory() / manifest["cases_file"]
    digest = hashlib.sha256()
    records: list[dict[str, Any]] = []
    actual_count = 0
    with path.open("rb") as stream:
        for index, line in enumerate(stream):
            digest.update(line)
            actual_count += 1
            if offset <= index < offset + count:
                records.append(json.loads(line))
    if digest.hexdigest() != manifest["cases_sha256"]:
        raise ValueError("Dataset checksum differs from manifest")
    if actual_count != manifest["case_count"]:
        raise ValueError("Dataset case count differs from manifest")
    return records


def generated_cases(options: SuiteOptions) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    error_types = (
        "missing_evaluation",
        "duplicate_evaluation",
        "unknown_trust_reference",
        "self_trust",
    )
    for index in range(options.count):
        pattern = PATTERNS[index % len(PATTERNS)]
        topology = TOPOLOGIES[index % len(TOPOLOGIES)]
        request, intended_leader = build_request(
            options.expert_count,
            options.alternative_count,
            pattern,
            topology,
            options.seed + index,
        )
        record: dict[str, Any] = {
            "id": f"generated-{index:04}",
            "kind": "valid",
            "tier": "generated",
            "pattern": pattern,
            "topology": topology,
            "seed": options.seed + index,
            "expert_count": options.expert_count,
            "alternative_count": options.alternative_count,
            "trust_relation_count": len(request.trust_relations),
            "intended_leader": intended_leader,
            "request": request.model_dump(mode="json"),
        }
        if index % 8 == 7:
            record = invalid_record(record["id"], record, error_types[(index // 8) % 4])
        records.append(record)
    return records


def check_case(record: dict[str, Any], service: GroupDecisionService) -> CaseOutcome:
    case_id = record["id"]
    kind: Kind = record["kind"]
    checks: list[str] = []
    try:
        request = GroupDecisionRequest.model_validate(record["request"])
        report = inspect_request(request)
        if kind == "invalid":
            actual_codes = {issue.code for issue in report.errors}
            expected_codes = set(record["expected_error_codes"])
            if not actual_codes or actual_codes != expected_codes:
                raise AssertionError(f"Validation codes: {sorted(actual_codes)}")
            checks.append("expected_validation_errors")
            try:
                service.evaluate(request)
            except ValidationError:
                checks.append("evaluation_rejects_invalid_request")
            else:
                raise AssertionError("Evaluation accepted an invalid request")
        else:
            if not report.valid:
                raise AssertionError(f"Unexpected validation errors: {report.errors}")
            checks.append("valid_request")
            result = service.evaluate(request)
            feasible = {
                alternative.id for alternative in request.alternatives if alternative.feasible
            }
            if set(result.ranking) != feasible or len(result.ranking) != len(feasible):
                raise AssertionError("Ranking does not cover feasible alternatives")
            checks.append("feasible_ranking")
            if not math.isclose(
                sum(item.resulting_weight for item in result.expert_characteristics),
                1,
                abs_tol=1e-9,
            ):
                raise AssertionError("Expert weights do not sum to one")
            checks.append("normalized_weights")
            grouped = [
                expert_id for group in result.expert_groups for expert_id in group.expert_ids
            ]
            if sorted(grouped) != sorted(expert.id for expert in request.experts):
                raise AssertionError("Groups do not partition experts")
            checks.append("expert_partition")
            if not 0 <= result.consensus.integral <= 1:
                raise AssertionError("Consensus is outside [0, 1]")
            checks.append("consensus_range")
            if record.get("intended_leader") is not None:
                if result.ranking[0] != record["intended_leader"]:
                    raise AssertionError("Unanimous leader changed")
                checks.append("intended_leader")
            if "baseline" in record:
                baseline = record["baseline"]
                scores = {
                    item.alternative_id: item.ranking_value for item in result.alternative_scores
                }
                if result.ranking != baseline["ranking"]:
                    raise AssertionError("Ranking differs from baseline")
                if scores.keys() != baseline["scores"].keys() or any(
                    not math.isclose(value, baseline["scores"][key], abs_tol=1e-9)
                    for key, value in scores.items()
                ):
                    raise AssertionError("Scores differ from baseline")
                if not math.isclose(
                    result.consensus.integral,
                    baseline["integral_consensus"],
                    abs_tol=1e-9,
                ):
                    raise AssertionError("Consensus differs from baseline")
                if len(result.expert_groups) != baseline["group_count"]:
                    raise AssertionError("Group count differs from baseline")
                checks.append("baseline_result")
        return CaseOutcome(id=case_id, kind=kind, passed=True, checks=checks)
    except (AssertionError, ValueError, DecisionError) as exc:
        return CaseOutcome(id=case_id, kind=kind, passed=False, checks=checks, error=str(exc))


def run_suite(options: SuiteOptions, service: GroupDecisionService) -> SuiteOutcome:
    records = (
        dataset_cases(options.offset, options.count)
        if options.mode == "dataset"
        else generated_cases(options)
    )
    results = [check_case(record, service) for record in records]
    passed = sum(result.passed for result in results)
    return SuiteOutcome(
        mode=options.mode,
        checked=len(results),
        passed=passed,
        failed=len(results) - passed,
        results=results,
    )
