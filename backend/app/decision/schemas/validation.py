from typing import Literal

from app.decision.schemas.models import StrictModel


class ValidationIssue(StrictModel):
    code: str
    message: str
    location: str
    severity: Literal["error", "warning"]


class ValidationReport(StrictModel):
    valid: bool
    errors: list[ValidationIssue]
    warnings: list[ValidationIssue]
    expert_count: int
    feasible_alternative_count: int
    evaluation_count: int
    trust_relation_count: int
