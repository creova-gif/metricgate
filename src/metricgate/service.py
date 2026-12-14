"""The governed query path shared by the MCP tool and direct callers."""

from __future__ import annotations

from typing import Any

from metricgate.backends import Backend, Rows
from metricgate.compiler import Compiler
from metricgate.enterprise import GovernanceContext
from metricgate.schema import MetricQuery, SemanticLayer


def query_governed_metric(
    layer: SemanticLayer,
    backend: Backend,
    metric: str,
    *,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    governance: GovernanceContext | None = None,
) -> Rows:
    """Compile, verify, optionally enterprise-govern, and execute a metric."""
    compiler = Compiler(layer, dialect=backend.dialect)
    query = MetricQuery(
        metric=metric,
        dimensions=list(dimensions or []),
        filters=dict(filters or {}),
        limit=limit,
    )
    sql = compiler.compile(query)

    if governance is not None and (governance.org_id or governance.max_result_bytes):
        from metricgate import enterprise

        if governance.org_id:
            sql = enterprise.apply_row_level_security(
                sql, layer, governance.org_id, backend.dialect
            )
        if governance.max_result_bytes:
            return enterprise.enforce_cost_budget(
                backend,
                sql,
                governance.max_result_bytes,
                governance.max_scanned_bytes,
            )
    return backend.execute(sql)
