class DecisionError(Exception):
    pass


class ValidationError(DecisionError):
    pass


class InvalidExpertError(ValidationError):
    pass


class InvalidEvaluationError(ValidationError):
    pass


class InvalidTrustRelationError(ValidationError):
    pass


class GroupingError(DecisionError):
    pass


class ConsensusCalculationError(DecisionError):
    pass


class AggregationError(DecisionError):
    pass
