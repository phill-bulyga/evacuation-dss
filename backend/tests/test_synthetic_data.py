from app.decision import GroupDecisionService
from app.decision.services.validation import inspect_request
from synthetic_data.generate import build_request, invalid_record, valid_record


def test_unanimous_case_has_intended_leader() -> None:
    request, intended = build_request(5, 3, "unanimous", "cycle", 17)
    record = valid_record(
        "unit-0001", "small", "unanimous", "cycle", 17, request, intended, GroupDecisionService()
    )
    assert record["baseline"]["ranking"][0] == intended
    assert inspect_request(request).valid


def test_invalid_variants_have_expected_validation_error() -> None:
    request, intended = build_request(5, 3, "majority", "chain", 31)
    source = valid_record(
        "unit-0002", "small", "majority", "chain", 31, request, intended, GroupDecisionService()
    )
    for error_type in (
        "missing_evaluation",
        "duplicate_evaluation",
        "unknown_trust_reference",
        "self_trust",
    ):
        record = invalid_record("unit-invalid", source, error_type)
        assert error_type in record["expected_error_codes"]
