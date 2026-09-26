from app.decision.domain.exceptions import AggregationError
from app.decision.schemas.models import FuzzyValue


class WeightedFuzzyMean:
    def aggregate(self, values: list[FuzzyValue], weights: list[float]) -> FuzzyValue:
        if not values or len(values) != len(weights):
            raise AggregationError("Values and weights must have the same nonzero length")
        total = sum(weights)
        if total <= 0 or any(weight < 0 for weight in weights):
            raise AggregationError("Weights must be nonnegative and have a positive sum")
        pairs = list(zip(values, weights, strict=True))
        return FuzzyValue(
            low=sum(value.low * weight for value, weight in pairs) / total,
            mode=sum(value.mode * weight for value, weight in pairs) / total,
            high=sum(value.high * weight for value, weight in pairs) / total,
        )
