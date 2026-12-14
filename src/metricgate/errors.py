"""MetricGate error types."""


class MetricGateError(Exception):
    """Base error for all metricgate failures."""


class SchemaError(MetricGateError):
    """Invalid metrics.yaml or unknown model/metric/field references."""


class GovernanceError(MetricGateError):
    """Request violates the declared governance policy (dimensions, filters, joins)."""


class UnsafeSqlError(MetricGateError):
    """Compiled or supplied SQL failed the read-only verifier."""


class CostExceededError(MetricGateError):
    """Query exceeded the configured cost budget (ee circuit breaker)."""
