"""Enterprise feature tests: RLS injection and cost circuit breaker."""

from __future__ import annotations

import pytest

from ee.cost import CostGovernor
from ee.rls import apply_rls
from metricgate.backends import DuckDBBackend
from metricgate.compiler import compile_metric
from metricgate.enterprise import GovernanceContext
from metricgate.errors import CostExceededError, GovernanceError
from metricgate.schema import SemanticLayer
from metricgate.service import query_governed_metric


def test_rls_injects_tenant_predicates(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "revenue", dimensions=["customers.segment"])
    rewritten = apply_rls(sql, layer, org_id="org-a")
    assert "orders.org_id = 'org-a'" in rewritten
    assert "customers.org_id = 'org-a'" in rewritten


def test_rls_scopes_results(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    sql = apply_rls(
        compile_metric(layer, "revenue"), layer, org_id="org-a"
    )
    assert backend.execute(sql) == [{"revenue": 150.0}]


def test_rls_org_b(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    sql = apply_rls(
        compile_metric(layer, "revenue"), layer, org_id="org-b"
    )
    assert backend.execute(sql) == [{"revenue": 200.0}]


def test_rls_output_still_verified(layer: SemanticLayer) -> None:
    sql = apply_rls(
        compile_metric(layer, "revenue"), layer, org_id="org-a"
    )
    from metricgate.verify import verify_read_only

    assert verify_read_only(sql, layer.catalog()) == sql


def test_ee_governance_requires_license(
    layer: SemanticLayer,
    backend: DuckDBBackend,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SORVEX_LICENSE_KEY", raising=False)
    with pytest.raises(GovernanceError):
        query_governed_metric(
            layer,
            backend,
            "revenue",
            governance=GovernanceContext(org_id="org-a"),
        )


def test_ee_rls_end_to_end_with_license(
    layer: SemanticLayer,
    backend: DuckDBBackend,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SORVEX_LICENSE_KEY", "svx_ent_" + "x" * 24)
    rows = query_governed_metric(
        layer, backend, "revenue", governance=GovernanceContext(org_id="org-a")
    )
    assert rows == [{"revenue": 150.0}]


def test_cost_breaker_result_bytes() -> None:
    class FakeBackend:
        dialect = "duckdb"

        def execute(self, sql: str) -> list[dict[str, int]]:
            return [{"v": i} for i in range(100)]

    governor = CostGovernor(max_result_bytes=10)
    with pytest.raises(CostExceededError):
        governor.execute(FakeBackend(), "SELECT 1")


def test_cost_breaker_passes_under_budget() -> None:
    class FakeBackend:
        dialect = "duckdb"

        def execute(self, sql: str) -> list[dict[str, int]]:
            return [{"v": 1}]

    rows = CostGovernor(max_result_bytes=4096).execute(FakeBackend(), "SELECT 1")
    assert rows == [{"v": 1}]


def test_cost_breaker_scanned_bytes() -> None:
    class BQFake:
        dialect = "bigquery"

        def estimate_scanned_bytes(self, sql: str) -> int:
            return 10_000

        def execute(self, sql: str) -> list[dict[str, int]]:
            return []

    governor = CostGovernor(max_result_bytes=4096, max_scanned_bytes=100)
    with pytest.raises(CostExceededError):
        governor.execute(BQFake(), "SELECT 1")


def test_cost_governor_via_service(
    layer: SemanticLayer,
    backend: DuckDBBackend,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SORVEX_LICENSE_KEY", "svx_ent_" + "x" * 24)
    rows = query_governed_metric(
        layer,
        backend,
        "order_count",
        governance=GovernanceContext(max_result_bytes=4096),
    )
    assert rows == [{"order_count": 3}]
