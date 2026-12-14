"""The governed query path shared by the MCP tool and direct callers."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from metricgate.audit import AuditLogger
from metricgate.backends import Backend, Rows
from metricgate.cache import ResultCache, cache_key
from metricgate.compiler import Compiler
from metricgate.enterprise import GovernanceContext
from metricgate.errors import GovernanceError
from metricgate.schema import MetricQuery, SemanticLayer, TimeComparison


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


def _governed_sql(
    layer: SemanticLayer,
    compiler: Compiler,
    query: MetricQuery,
    governance: GovernanceContext | None,
    applied: dict[str, Any],
) -> str:
    """Compile then apply ee/ rewrites (RLS, column policies)."""
    sql = compiler.compile(query)
    if governance is not None and (governance.org_id or governance.role):
        from metricgate import enterprise

        if governance.org_id:
            sql = enterprise.apply_row_level_security(
                sql, layer, governance.org_id, compiler.dialect
            )
            applied["org_id"] = governance.org_id
        if governance.role:
            sql = enterprise.apply_column_policies(
                sql, layer, governance.role, compiler.dialect
            )
            applied["role"] = governance.role
    return sql


def _run_governed(
    layer: SemanticLayer,
    backend: Backend,
    query: MetricQuery,
    governance: GovernanceContext | None,
    applied: dict[str, Any],
    cache: ResultCache | None,
    period: tuple[str, str] | None = None,
) -> tuple[str, Rows]:
    """One governed pass: compile -> ee/ rewrite -> (cached) execute."""
    compiler = Compiler(layer, dialect=backend.dialect)
    sql = _governed_sql(layer, compiler, query, governance, applied)
    key = cache_key(
        query.metric_names(),
        query.dimensions,
        query.filters,
        schema_version=layer.version,
        dialect=backend.dialect,
        org_id=governance.org_id if governance else None,
        role=governance.role if governance else None,
        period=period,
    )
    if cache is not None:
        hit = cache.get(key)
        if hit is not None:
            applied["cache"] = "hit"
            return sql, hit
    if governance is not None and governance.max_result_bytes:
        from metricgate import enterprise

        applied["max_result_bytes"] = governance.max_result_bytes
        applied["max_scanned_bytes"] = governance.max_scanned_bytes
        rows = enterprise.enforce_cost_budget(
            backend, sql, governance.max_result_bytes, governance.max_scanned_bytes
        )
    else:
        rows = backend.execute(sql)
    if cache is not None:
        cache.set(key, rows)
    return sql, rows


def _merge_periods(
    names: list[str],
    dimensions: list[str],
    current: Rows,
    prior: Rows,
) -> Rows:
    """Outer-join current/prior rows on dimension values; add __prior/__delta."""
    dim_keys = [d.split(".")[-1] for d in dimensions]

    def key_of(row: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(row.get(d) for d in dim_keys)

    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in prior:
        merged.setdefault(key_of(row), {})["prior"] = row
    for row in current:
        merged.setdefault(key_of(row), {})["current"] = row

    out: Rows = []
    for pair in merged.values():
        cur = pair.get("current") or {}
        pri = pair.get("prior") or {}
        merged_row: dict[str, Any] = {
            d: cur.get(d, pri.get(d)) for d in dim_keys
        }
        for name in names:
            c, p = cur.get(name), pri.get(name)
            merged_row[name] = c
            merged_row[f"{name}__prior"] = p
            merged_row[f"{name}__delta"] = (
                c - p if isinstance(c, (int, float)) and isinstance(p, (int, float))
                else None
            )
        out.append(merged_row)
    return out


def query_governed_metric_receipt(
    layer: SemanticLayer,
    backend: Backend,
    metric: str = "",
    *,
    metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    governance: GovernanceContext | None = None,
    audit: AuditLogger | None = None,
    compare: TimeComparison | None = None,
    cache: ResultCache | None = None,
) -> QueryReceipt:
    """Compile, verify, enterprise-govern, execute — and return the receipt.

    ``metrics`` issues one multi-metric query (shared base model,
    intersection-governed). ``compare`` runs the governed query twice over
    two declared date ranges and merges the results period-over-period.
    """
    try:
        query = MetricQuery(
            metric=metric,
            metrics=list(metrics or []),
            dimensions=list(dimensions or []),
            filters=dict(filters or {}),
            limit=limit,
        )
    except Exception as exc:
        raise GovernanceError(str(exc)) from exc

    names = query.metric_names()
    applied: dict[str, Any] = {}

    if compare is not None:
        for name in names:
            if compare.column not in layer.metric_named(name).filters:
                raise GovernanceError(
                    f"compare column {compare.column!r} is not a declared "
                    f"filter on metric {name!r}"
                )
        if compare.column in query.filters:
            raise GovernanceError(
                f"compare column {compare.column!r} already has a filter"
            )
        cur_q = query.model_copy(
            update={
                "filters": {
                    **query.filters,
                    compare.column: {"$between": list(compare.current)},
                }
            }
        )
        pri_q = query.model_copy(
            update={
                "filters": {
                    **query.filters,
                    compare.column: {"$between": list(compare.prior)},
                }
            }
        )
        cur_sql, cur_rows = _run_governed(
            layer, backend, cur_q, governance, applied, cache, compare.current
        )
        pri_sql, pri_rows = _run_governed(
            layer, backend, pri_q, governance, applied, cache, compare.prior
        )
        sql = f"{cur_sql}\n-- prior period\n{pri_sql}"
        rows = _merge_periods(names, query.dimensions, cur_rows, pri_rows)
        applied["compare"] = {
            "column": compare.column,
            "current": list(compare.current),
            "prior": list(compare.prior),
        }
    else:
        sql, rows = _run_governed(
            layer, backend, query, governance, applied, cache
        )

    audit_id = None
    if audit is not None:
        audit_id = audit.record(
            {
                "metric": names[0] if len(names) == 1 else names,
                "metrics": names,
                "dimensions": query.dimensions,
                "filters": query.filters,
                "dialect": backend.dialect,
                "sql": sql,
                "row_count": len(rows),
                "governance": applied,
            }
        )

    return QueryReceipt(
        metric=names[0] if len(names) == 1 else "",
        definition=(
            describe_metric(layer, names[0])
            if len(names) == 1
            else {name: describe_metric(layer, name) for name in names}
        ),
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
    metric: str = "",
    *,
    metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    governance: GovernanceContext | None = None,
    audit: AuditLogger | None = None,
    compare: TimeComparison | None = None,
    cache: ResultCache | None = None,
) -> Rows:
    """Compile, verify, optionally enterprise-govern, and execute a metric."""
    return query_governed_metric_receipt(
        layer,
        backend,
        metric,
        metrics=metrics,
        dimensions=dimensions,
        filters=filters,
        limit=limit,
        governance=governance,
        audit=audit,
        compare=compare,
        cache=cache,
    ).rows
