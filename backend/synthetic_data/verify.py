import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from app.decision import GroupDecisionService
from app.decision.schemas.models import GroupDecisionRequest
from app.decision.services.validation import inspect_request


def verify_dataset(directory: Path, limit: int | None = None) -> dict[str, Any]:
    manifest = json.loads((directory / "manifest.json").read_text())
    cases_path = directory / manifest["cases_file"]
    digest = hashlib.sha256()
    counts: Counter[str] = Counter()
    ids: set[str] = set()
    service = GroupDecisionService()
    with cases_path.open("rb") as stream:
        for index, line in enumerate(stream):
            digest.update(line)
            if limit is not None and index >= limit:
                continue
            record = json.loads(line)
            case_id = record["id"]
            if case_id in ids:
                raise AssertionError(f"Duplicate case ID: {case_id}")
            ids.add(case_id)
            request = GroupDecisionRequest.model_validate(record["request"])
            report = inspect_request(request)
            kind = record["kind"]
            counts[kind] += 1
            if kind == "invalid":
                actual_codes = sorted({issue.code for issue in report.errors})
                if actual_codes != record["expected_error_codes"]:
                    raise AssertionError(f"Unexpected errors in {case_id}: {actual_codes}")
                continue
            if kind != "valid" or not report.valid:
                raise AssertionError(f"Expected a valid request in {case_id}")
            result = service.evaluate(request)
            baseline = record["baseline"]
            if result.ranking != baseline["ranking"]:
                raise AssertionError(f"Ranking changed in {case_id}")
            if (
                record["intended_leader"] is not None
                and result.ranking[0] != record["intended_leader"]
            ):
                raise AssertionError(f"Unanimous leader was lost in {case_id}")
            if len(result.expert_groups) != baseline["group_count"]:
                raise AssertionError(f"Group count changed in {case_id}")
            if not math.isclose(
                result.consensus.integral, baseline["integral_consensus"], abs_tol=1e-9
            ):
                raise AssertionError(f"Consensus changed in {case_id}")
            scores = {item.alternative_id: item.ranking_value for item in result.alternative_scores}
            if scores.keys() != baseline["scores"].keys():
                raise AssertionError(f"Score IDs changed in {case_id}")
            for alternative_id, score in scores.items():
                if not math.isclose(score, baseline["scores"][alternative_id], abs_tol=1e-9):
                    raise AssertionError(f"Score changed in {case_id}: {alternative_id}")
    if digest.hexdigest() != manifest["cases_sha256"]:
        raise AssertionError("Dataset checksum differs from manifest")
    if cases_path.stat().st_size != manifest["cases_bytes"]:
        raise AssertionError("Dataset byte size differs from manifest")
    if limit is None:
        if sum(counts.values()) != manifest["case_count"]:
            raise AssertionError("Case count differs from manifest")
        if (
            counts["valid"] != manifest["valid_count"]
            or counts["invalid"] != manifest["invalid_count"]
        ):
            raise AssertionError("Case kinds differ from manifest")
    return {
        "checked": sum(counts.values()),
        "valid": counts["valid"],
        "invalid": counts["invalid"],
        "sha256": digest.hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path, nargs="?", default=Path("../datasets/synthetic/v1"))
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    print(json.dumps(verify_dataset(args.directory, args.limit), indent=2))


if __name__ == "__main__":
    main()
