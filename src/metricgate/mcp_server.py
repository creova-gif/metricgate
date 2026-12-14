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
from metricgate.schema import SemanticLayer
from metricgate.service import (
    describe_metric,
    list_metrics,
    query_governed_metric_receipt,
)


def create_server(
    layer: SemanticLayer, backend: Backend, *, name: str = "metricgate"
) -> Any:
    """Build a FastMCP server with the governed metric tool registered."""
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
        metric: str,
        dimensions: list[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """Query a governed metric; returns rows plus the verifiable receipt
        (definition, schema version, compiled SQL, verification stamp)."""
        return query_governed_metric_receipt(
            layer,
            backend,
            metric,
            dimensions=dimensions,
            filters=filters,
            limit=limit,
            audit=audit,
        ).model_dump()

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
    create_server(layer, _backend_from_env()).run()


if __name__ == "__main__":
    main()
