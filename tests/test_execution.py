"""End-to-end execution tests: compiled SQL runs correctly on DuckDB."""

from __future__ import annotations

from metricgate.backends import DuckDBBackend
from metricgate.schema import SemanticLayer
from metricgate.service import query_governed_metric


def test_revenue_executes(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    rows = query_governed_metric(layer, backend, "revenue")
    assert rows == [{"revenue": 350.0}]


def test_revenue_by_status(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    rows = query_governed_metric(layer, backend, "revenue", dimensions=["status"])
    assert {r["status"]: r["revenue"] for r in rows} == {
        "paid": 300.0,
        "pending": 50.0,
    }


def test_revenue_joined_dimension(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    rows = query_governed_metric(
        layer, backend, "revenue", dimensions=["customers.segment"]
    )
    assert {r["segment"]: r["revenue"] for r in rows} == {
        "enterprise": 300.0,
        "smb": 50.0,
    }


def test_filter_and_limit(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    rows = query_governed_metric(
        layer,
        backend,
        "revenue",
        dimensions=["status"],
        filters={"status": "paid"},
        limit=5,
    )
    assert rows == [{"revenue": 300.0, "status": "paid"}]


def test_mcp_tool_surface(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    # The MCP adapter is thin: verify the function path it wraps end-to-end.
    import importlib

    importlib.import_module("metricgate.mcp_server")
    rows = query_governed_metric(
        layer, backend, "order_count", filters={"created_at": {"$gte": "2026-01-02"}}
    )
    assert rows == [{"order_count": 2}]
