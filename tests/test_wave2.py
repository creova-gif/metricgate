"""Wave-2 expansion tests: real backend adapters (E3) and http auth (E4)."""

from __future__ import annotations

import asyncio
from typing import Any, Self

import pytest
import sqlglot

from metricgate.backends import BigQueryBackend, PostgresBackend
from metricgate.compiler import Compiler
from metricgate.schema import MetricQuery, SemanticLayer
from metricgate.server_http import BearerAuthMiddleware, build_http_app

# --- E3: Postgres adapter over an injected connection ---


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]], columns: list[str]) -> None:
        self._rows = rows
        self._columns = columns
        self.executed: str | None = None
        self.description = [_Col(c) for c in columns]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str) -> None:
        self.executed = sql

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows


class _Col:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeConn:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor


def test_postgres_execute_maps_rows() -> None:
    cursor = _FakeCursor([(350.0,)], ["revenue"])
    backend = PostgresBackend("postgresql://unused", conn=_FakeConn(cursor))
    rows = backend.execute("SELECT 350.0 AS revenue")
    assert rows == [{"revenue": 350.0}]
    assert cursor.executed == "SELECT 350.0 AS revenue"


def test_postgres_dialect_sql_parses(layer: SemanticLayer) -> None:
    sql = Compiler(layer, dialect="postgres").compile(
        MetricQuery(metric="revenue", dimensions=["status"])
    )
    parsed = sqlglot.parse_one(sql, read="postgres")
    assert parsed is not None
    assert "LIMIT" in sql.upper()


# --- E3: BigQuery adapter over an injected client ---


class _FakeJob:
    total_bytes_processed = 123_456

    def result(self) -> list[dict[str, Any]]:
        return [{"revenue": 350.0}]


class _FakeBQClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def query(self, sql: str, **kwargs: Any) -> _FakeJob:
        self.calls.append((sql, kwargs))
        return _FakeJob()


def test_bigquery_dry_run_estimate() -> None:
    client = _FakeBQClient()
    backend = BigQueryBackend(client=client)
    assert backend.estimate_scanned_bytes("SELECT 1") == 123_456
    assert client.calls[0][1] == {"dry_run": True}


def test_bigquery_execute_maps_rows() -> None:
    backend = BigQueryBackend(client=_FakeBQClient())
    assert backend.execute("SELECT 1") == [{"revenue": 350.0}]


def test_bigquery_dialect_sql_parses(layer: SemanticLayer) -> None:
    sql = Compiler(layer, dialect="bigquery").compile(
        MetricQuery(metric="revenue", filters={"status": "paid"})
    )
    parsed = sqlglot.parse_one(sql, read="bigquery")
    assert parsed is not None


# --- E4: bearer auth middleware + http app ---


def _scope(path: str = "/mcp", headers: list[tuple[bytes, bytes]] | None = None) -> dict[str, Any]:
    return {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": headers or [],
        "scheme": "http",
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 5000),
    }


class _InnerApp:
    def __init__(self) -> None:
        self.called = False

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.called = True
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


class _Collector:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def __call__(self, event: dict[str, Any]) -> None:
        self.events.append(event)


def _run(app: Any, scope: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    inner_called = isinstance(app.app, _InnerApp)
    collector = _Collector()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    asyncio.run(app(scope, receive, collector))
    return inner_called and app.app.called, collector.events


def test_bearer_auth_rejects_missing_header() -> None:
    inner = _InnerApp()
    app = BearerAuthMiddleware(inner, {"s3cret": None})
    called, events = _run(app, _scope())
    assert not called
    assert events[0]["status"] == 401


def test_bearer_auth_rejects_wrong_token() -> None:
    inner = _InnerApp()
    app = BearerAuthMiddleware(inner, {"s3cret": None})
    called, _ = _run(
        app, _scope(headers=[(b"authorization", b"Bearer wrong")])
    )
    assert not called


def test_bearer_auth_accepts_valid_token() -> None:
    inner = _InnerApp()
    app = BearerAuthMiddleware(inner, {"s3cret": None})
    called, events = _run(
        app, _scope(headers=[(b"authorization", b"Bearer s3cret")])
    )
    assert called
    assert events[0]["status"] == 200


@pytest.mark.skipif(
    __import__("importlib").util.find_spec("mcp") is None,
    reason="mcp extra not installed",
)
def test_build_http_app_wraps_with_auth(layer: SemanticLayer) -> None:
    from metricgate.backends import DuckDBBackend

    app = build_http_app(layer, DuckDBBackend(), token="tok")
    assert isinstance(app, BearerAuthMiddleware)


def test_build_http_app_no_token_unwrapped(layer: SemanticLayer) -> None:
    pytest.importorskip("mcp")
    from metricgate.backends import DuckDBBackend

    app = build_http_app(layer, DuckDBBackend())
    assert not isinstance(app, BearerAuthMiddleware)
