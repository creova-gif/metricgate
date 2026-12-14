"""MetricGate: governed semantic layer & verified SQL compiler for AI agents."""

from metricgate.audit import AuditError, AuditLogger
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
from metricgate.identity import CallerIdentity
from metricgate.schema import MetricQuery, SemanticLayer
from metricgate.service import (
    QueryReceipt,
    describe_metric,
    list_metrics,
    query_governed_metric,
    query_governed_metric_receipt,
)
from metricgate.verify import verify_read_only


def healthcheck() -> str:
    return "ok"


__all__ = [
    "AuditError",
    "AuditLogger",
    "Backend",
    "BigQueryBackend",
    "CallerIdentity",
    "Compiler",
    "CostExceededError",
    "DuckDBBackend",
    "GovernanceContext",
    "GovernanceError",
    "MetricGateError",
    "MetricQuery",
    "PostgresBackend",
    "QueryReceipt",
    "SchemaError",
    "SemanticLayer",
    "UnsafeSqlError",
    "compile_metric",
    "describe_metric",
    "healthcheck",
    "list_metrics",
    "query_governed_metric",
    "query_governed_metric_receipt",
    "verify_read_only",
]
