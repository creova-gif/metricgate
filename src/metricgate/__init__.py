"""MetricGate: governed semantic layer & verified SQL compiler for AI agents."""

from metricgate.backends import Backend, BigQueryBackend, DuckDBBackend, PostgresBackend
from metricgate.compiler import Compiler, compile_metric
from metricgate.enterprise import GovernanceContext
from metricgate.errors import (
    CostExceededError,
    GovernanceError,
    MetricGateError,
    SchemaError,
    UnsafeSqlError,
)
from metricgate.schema import MetricQuery, SemanticLayer
from metricgate.service import query_governed_metric
from metricgate.verify import verify_read_only


def healthcheck() -> str:
    return "ok"


__all__ = [
    "Backend",
    "BigQueryBackend",
    "Compiler",
    "CostExceededError",
    "DuckDBBackend",
    "GovernanceContext",
    "GovernanceError",
    "MetricGateError",
    "MetricQuery",
    "PostgresBackend",
    "SchemaError",
    "SemanticLayer",
    "UnsafeSqlError",
    "compile_metric",
    "healthcheck",
    "query_governed_metric",
    "verify_read_only",
]
