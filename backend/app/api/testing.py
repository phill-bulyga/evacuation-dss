from typing import Any

from fastapi import APIRouter, HTTPException

from app.api.dependencies import ServiceDependency
from synthetic_data.runner import (
    SuiteOptions,
    SuiteOutcome,
    dataset_manifest,
    generated_cases,
    run_suite,
)

router = APIRouter(prefix="/api/v1/decision/testing", tags=["decision testing"])


@router.get("/dataset")
def dataset_info() -> dict[str, Any]:
    try:
        return dataset_manifest()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"Dataset unavailable: {exc}") from exc


@router.post("/generate")
def generate_cases(options: SuiteOptions) -> list[dict[str, Any]]:
    return generated_cases(options)


@router.post("/run", response_model=SuiteOutcome)
def run_cases(options: SuiteOptions, service: ServiceDependency) -> SuiteOutcome:
    try:
        return run_suite(options, service)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"Dataset unavailable: {exc}") from exc
