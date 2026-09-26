from fastapi import APIRouter

from app.decision.schemas.models import GroupDecisionRequest
from app.decision.schemas.validation import ValidationReport
from app.decision.services.validation import inspect_request

router = APIRouter(prefix="/api/v1/decision", tags=["decision validation"])


@router.post("/validate", response_model=ValidationReport)
def validate(request: GroupDecisionRequest) -> ValidationReport:
    return inspect_request(request)
