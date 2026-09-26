from collections import Counter

from app.decision.schemas.models import GroupDecisionRequest
from app.decision.schemas.validation import ValidationIssue, ValidationReport


def inspect_request(request: GroupDecisionRequest) -> ValidationReport:
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []
    expert_ids = [expert.id for expert in request.experts]
    alternative_ids = [alternative.id for alternative in request.alternatives]
    known_experts = set(expert_ids)
    known_alternatives = set(alternative_ids)
    feasible_ids = {alternative.id for alternative in request.alternatives if alternative.feasible}
    for expert_id, count in Counter(expert_ids).items():
        if count > 1:
            errors.append(
                ValidationIssue(
                    code="duplicate_expert",
                    message=f"Expert {expert_id} appears {count} times",
                    location="experts",
                    severity="error",
                )
            )
    for alternative_id, count in Counter(alternative_ids).items():
        if count > 1:
            errors.append(
                ValidationIssue(
                    code="duplicate_alternative",
                    message=f"Alternative {alternative_id} appears {count} times",
                    location="alternatives",
                    severity="error",
                )
            )
    if not feasible_ids:
        errors.append(
            ValidationIssue(
                code="no_feasible_alternative",
                message="At least one feasible alternative is required",
                location="alternatives",
                severity="error",
            )
        )
    evaluated: set[tuple[str, str]] = set()
    for index, evaluation in enumerate(request.evaluations):
        pair = (evaluation.expert_id, evaluation.alternative_id)
        if (
            evaluation.expert_id not in known_experts
            or evaluation.alternative_id not in known_alternatives
        ):
            errors.append(
                ValidationIssue(
                    code="unknown_evaluation_reference",
                    message="Evaluation references an unknown expert or alternative",
                    location=f"evaluations[{index}]",
                    severity="error",
                )
            )
        if pair in evaluated:
            errors.append(
                ValidationIssue(
                    code="duplicate_evaluation",
                    message=f"Duplicate evaluation for {pair[0]} and {pair[1]}",
                    location=f"evaluations[{index}]",
                    severity="error",
                )
            )
        evaluated.add(pair)
    for expert_id in sorted(known_experts):
        for alternative_id in sorted(feasible_ids):
            if (expert_id, alternative_id) not in evaluated:
                errors.append(
                    ValidationIssue(
                        code="missing_evaluation",
                        message=f"Missing evaluation for {expert_id} and {alternative_id}",
                        location="evaluations",
                        severity="error",
                    )
                )
    relation_pairs: set[tuple[str, str]] = set()
    connected_experts: set[str] = set()
    for index, relation in enumerate(request.trust_relations):
        pair = (relation.source_expert_id, relation.target_expert_id)
        if (
            relation.source_expert_id not in known_experts
            or relation.target_expert_id not in known_experts
        ):
            errors.append(
                ValidationIssue(
                    code="unknown_trust_reference",
                    message="Trust relation references an unknown expert",
                    location=f"trust_relations[{index}]",
                    severity="error",
                )
            )
        if relation.source_expert_id == relation.target_expert_id:
            errors.append(
                ValidationIssue(
                    code="self_trust",
                    message="Self trust relations are not accepted",
                    location=f"trust_relations[{index}]",
                    severity="error",
                )
            )
        if pair in relation_pairs:
            errors.append(
                ValidationIssue(
                    code="duplicate_trust_relation",
                    message=f"Duplicate trust relation from {pair[0]} to {pair[1]}",
                    location=f"trust_relations[{index}]",
                    severity="error",
                )
            )
        relation_pairs.add(pair)
        connected_experts.update(pair)
    if len(known_experts) > 1:
        for expert_id in sorted(known_experts - connected_experts):
            warnings.append(
                ValidationIssue(
                    code="isolated_expert",
                    message=f"Expert {expert_id} has no direct trust relationships",
                    location="trust_relations",
                    severity="warning",
                )
            )
    for alternative in request.alternatives:
        if not alternative.feasible:
            warnings.append(
                ValidationIssue(
                    code="excluded_alternative",
                    message=f"Alternative {alternative.id} will be excluded from ranking",
                    location="alternatives",
                    severity="warning",
                )
            )
    return ValidationReport(
        valid=not errors,
        errors=errors,
        warnings=warnings,
        expert_count=len(request.experts),
        feasible_alternative_count=len(feasible_ids),
        evaluation_count=len(request.evaluations),
        trust_relation_count=len(request.trust_relations),
    )
