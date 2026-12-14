"""MCP server exposing query_governed_metric.

The heavy lifting lives in service.py; this module is intentionally a thin
adapter. The `mcp` package is imported lazily so the core install does not
require it.
"""

from __future__ import annotations

import importlib
import os
from typing import Any

from metricgate.audit import AuditLogger
from metricgate.backends import Backend, DuckDBBackend
from metricgate.enterprise import GovernanceContext
from metricgate.identity import CallerIdentity, governance_from_identity
from metricgate.interpret import interpret_metric
from metricgate.schema import SemanticLayer, TimeComparison
from metricgate.service import (
    describe_metric,
    list_metrics,
    query_governed_metric_receipt,
)


def create_server(
    layer: SemanticLayer,
    backend: Backend,
    *,
    name: str = "metricgate",
    default_identity: CallerIdentity | None = None,
) -> Any:
    """Build a FastMCP server with the governed metric tool registered.

    ``default_identity`` supplies governance for transports with no per-request
    identity (stdio) — e.g. a single-tenant org pinned via METRICGATE_ORG_ID.
    Per-request identity stamped by the http transport always wins.
    """
    server_cls = None
    for module_name, attr in (
        ("mcp.server.mcpserver", "MCPServer"),  # mcp>=2
        ("mcp.server.fastmcp", "FastMCP"),      # mcp<2
    ):
        try:
            server_cls = getattr(importlib.import_module(module_name), attr)
            break
        except ImportError:
            continue
    if server_cls is None:
        raise ImportError(
            "create_server requires the 'mcp' package: pip install metricgate[mcp]"
        )

    server = server_cls(name)

    audit = AuditLogger.from_env()

    @server.tool()  # type: ignore[untyped-decorator]
    def governed_metric(
        metric: str = "",
        metrics: list[str] | None = None,
        dimensions: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
        compare: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Query one governed metric — or several sharing a base model via
        ``metrics`` — returning rows plus the verifiable receipt (definition,
        schema version, compiled SQL, verification stamp).

        ``compare`` is period-over-period: {"column": <declared filter field>,
        "current": [start, end], "prior": [start, end]}; results gain
        ``<metric>__prior`` and ``<metric>__delta`` columns.

        Tenant isolation and column policies come from the verified caller
        identity (http auth claims or server config) — never from arguments.
        """
        governance = governance_from_identity() or (
            GovernanceContext(org_id=default_identity.org_id, role=default_identity.role)
            if default_identity is not None
            else None
        )
        tc = TimeComparison.model_validate(compare) if compare else None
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
            compare=tc,
        ).model_dump()

    @server.tool()  # type: ignore[untyped-decorator]
    def interpret_metric_tool(text: str) -> dict[str, Any]:
        """Advisory natural-language interpretation (E9): maps free text to a
        proposed governed query — DSL only, never SQL, always re-validated
        against declared allowlists. Call governed_metric with the proposed
        arguments to execute under full verification."""
        return dict(interpret_metric(layer, text))

    @server.tool()  # type: ignore[untyped-decorator]
    def list_governed_metrics() -> list[dict[str, Any]]:
        """List every declared metric an agent may query."""
        return list_metrics(layer)

    @server.tool()  # type: ignore[untyped-decorator]
    def describe_governed_metric(metric: str) -> dict[str, Any]:
        """Return the full governed contract for one metric."""
        return describe_metric(layer, metric)

    return server


def _backend_from_env() -> Backend:
    # Lazy imports keep optional drivers (psycopg, google-cloud-bigquery) out of
    # the core install — same convention as backends.py.
    kind = os.environ.get("METRICGATE_BACKEND", "duckdb")
    if kind == "duckdb":
        return DuckDBBackend(os.environ.get("METRICGATE_DUCKDB", ":memory:"))
    if kind == "postgres":
        from metricgate.backends import PostgresBackend

        return PostgresBackend(os.environ["METRICGATE_POSTGRES_DSN"])
    if kind == "bigquery":
        from metricgate.backends import BigQueryBackend

        project = os.environ.get("METRICGATE_BQ_PROJECT")
        return BigQueryBackend(project or None)
    raise ValueError(f"unknown METRICGATE_BACKEND: {kind!r}")


def main() -> None:
    """Run the governed_metric MCP server over stdio.

    Configuration is read from the environment:

    - METRICGATE_SCHEMA (required): path to a metrics.yaml file
    - METRICGATE_BACKEND: duckdb (default) | postgres | bigquery
    - METRICGATE_DUCKDB / METRICGATE_POSTGRES_DSN / METRICGATE_BQ_PROJECT
    """
    schema_path = os.environ.get("METRICGATE_SCHEMA")
    if not schema_path:
        raise SystemExit("METRICGATE_SCHEMA is required (path to metrics.yaml)")
    layer = SemanticLayer.from_yaml(schema_path)
    org_id = os.environ.get("METRICGATE_ORG_ID")
    role = os.environ.get("METRICGATE_ROLE")
    default_identity = (
        CallerIdentity(org_id=org_id, role=role)
        if org_id or role
        else None
    )
    create_server(
        layer, _backend_from_env(), default_identity=default_identity
    ).run()


if __name__ == "__main__":
    main()
