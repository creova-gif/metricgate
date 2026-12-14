"""The governed query path shared by the MCP tool and direct callers."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from metricgate.audit import AuditLogger
from metricgate.backends import Backend, Rows
from metricgate.compiler import Compiler
from metricgate.enterprise import GovernanceContext
from metricgate.schema import MetricQuery, SemanticLayer


class QueryReceipt(BaseModel):
    """Verifiable evidence envelope for one governed query (E2).

    Every governed answer carries the metric definition, the schema version it
    was compiled against, the exact SQL that ran, and the verification stamp —
    a receipt a finance lead or auditor can check.
    """

    metric: str
    definition: dict[str, Any]
    schema_version: str
    dialect: str
    sql: str
    verified: bool
    governance: dict[str, Any]
    audit_id: str | None
    rows: Rows


def list_metrics(layer: SemanticLayer) -> list[dict[str, Any]]:
    """Discovery surface (E1): every declared metric, summarized."""
    return [
        {
            "name": m.name,
            "description": m.description,
            "measure": m.measure.type,
            "model": m.model,
            "dimensions": list(m.dimensions),
            "limit_max": m.limit_max,
        }
        for m in layer.metrics
    ]


def describe_metric(layer: SemanticLayer, name: str) -> dict[str, Any]:
    """Discovery surface (E1): full contract for one metric."""
    metric = layer.metric_named(name)  # raises SchemaError for unknown names
    base = layer.model_named(metric.model)
    return {
        "name": metric.name,
        "description": metric.description,
        "model": metric.model,
        "base_table": base.table,
        "measure": {"type": metric.measure.type, "column": metric.measure.column},
        "dimensions": list(metric.dimensions),
        "filters": list(metric.filters),
        "limit_max": metric.limit_max,
        "schema_version": layer.version,
    }


def query_governed_metric_receipt(
    layer: SemanticLayer,
    backend: Backend,
    metric: str,
    *,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    governance: GovernanceContext | None = None,
    audit: AuditLogger | None = None,
) -> QueryReceipt:
    """Compile, verify, enterprise-govern, execute — and return the receipt."""
    compiler = Compiler(layer, dialect=backend.dialect)
    query = MetricQuery(
        metric=metric,
        dimensions=list(dimensions or []),
        filters=dict(filters or {}),
        limit=limit,
    )
    sql = compiler.compile(query)

    applied: dict[str, Any] = {}
    if governance is not None and (
        governance.org_id or governance.role or governance.max_result_bytes
    ):
        from metricgate import enterprise

        if governance.org_id:
            sql = enterprise.apply_row_level_security(
                sql, layer, governance.org_id, backend.dialect
            )
            applied["org_id"] = governance.org_id
        if governance.role:
            sql = enterprise.apply_column_policies(
                sql, layer, governance.role, backend.dialect
            )
            applied["role"] = governance.role
        if governance.max_result_bytes:
            applied["max_result_bytes"] = governance.max_result_bytes
            applied["max_scanned_bytes"] = governance.max_scanned_bytes
            rows = enterprise.enforce_cost_budget(
                backend,
                sql,
                governance.max_result_bytes,
                governance.max_scanned_bytes,
            )
        else:
            rows = backend.execute(sql)
    else:
        rows = backend.execute(sql)

    audit_id = None
    if audit is not None:
        audit_id = audit.record(
            {
                "metric": metric,
                "dimensions": query.dimensions,
                "filters": query.filters,
                "dialect": backend.dialect,
                "sql": sql,
                "row_count": len(rows),
                "governance": applied,
            }
        )

    return QueryReceipt(
        metric=metric,
        definition=describe_metric(layer, metric),
        schema_version=layer.version,
        dialect=backend.dialect,
        sql=sql,
        verified=True,  # compile() raises before returning unverified SQL
        governance=applied,
        audit_id=audit_id,
        rows=rows,
    )


def query_governed_metric(
    layer: SemanticLayer,
    backend: Backend,
    metric: str,
    *,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    governance: GovernanceContext | None = None,
    audit: AuditLogger | None = None,
) -> Rows:
    """Compile, verify, optionally enterprise-govern, and execute a metric."""
    return query_governed_metric_receipt(
        layer,
        backend,
        metric,
        dimensions=dimensions,
        filters=filters,
        limit=limit,
        governance=governance,
        audit=audit,
    ).rows
