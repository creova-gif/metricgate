"""Wave-4 expansion tests: multi-metric + time intelligence (E8),
NL interpretation (E9), result cache (E10)."""

from __future__ import annotations

import time
from typing import Any

import pytest

from metricgate.backends import DuckDBBackend
from metricgate.cache import ResultCache, cache_key
from metricgate.compiler import Compiler
from metricgate.enterprise import GovernanceContext
from metricgate.errors import GovernanceError
from metricgate.interpret import interpret_metric
from metricgate.schema import MetricQuery, SemanticLayer, TimeComparison
from metricgate.service import query_governed_metric_receipt

# --- E8: multi-metric queries ---


def test_multi_metric_compile_and_execute(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    receipt = query_governed_metric_receipt(
        layer,
        backend,
        metrics=["revenue", "order_count"],
        dimensions=["status"],
    )
    by_status = {r["status"]: r for r in receipt.rows}
    assert by_status["paid"]["revenue"] == 300.0
    assert by_status["paid"]["order_count"] == 2
    assert by_status["pending"]["revenue"] == 50.0


def test_multi_metric_requires_shared_base(layer: SemanticLayer) -> None:
    query = MetricQuery(metrics=["revenue", "revenue_by_customer"])
    # Same base model — compiles fine.
    Compiler(layer).compile(query)


def test_multi_metric_intersection_governance(layer: SemanticLayer) -> None:
    # 'customers.segment' is not a dimension of order_count.
    with pytest.raises(GovernanceError, match="not allowed"):
        Compiler(layer).compile(
            MetricQuery(
                metrics=["revenue", "order_count"],
                dimensions=["customers.segment"],
            )
        )


def test_metric_and_metrics_mutually_exclusive(layer: SemanticLayer) -> None:
    with pytest.raises(Exception, match="exactly one"):
        MetricQuery(metric="revenue", metrics=["order_count"])
    with pytest.raises(Exception, match="exactly one"):
        MetricQuery()


# --- E8: period-over-period comparison ---


def test_compare_period_over_period(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    receipt = query_governed_metric_receipt(
        layer,
        backend,
        "revenue",
        compare=TimeComparison(
            column="created_at",
            current=("2026-01-02", "2026-01-31"),
            prior=("2026-01-01", "2026-01-01"),
        ),
    )
    row = receipt.rows[0]
    assert row["revenue"] == 250.0  # pending 50 + org-b paid 200
    assert row["revenue__prior"] == 100.0
    assert row["revenue__delta"] == 150.0
    assert receipt.governance["compare"]["column"] == "created_at"


def test_compare_requires_declared_filter(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError, match="not a declared filter"):
        query_governed_metric_receipt(
            layer,
            DuckDBBackend(),
            "revenue",
            compare=TimeComparison(
                column="org_id",
                current=("a", "b"),
                prior=("c", "d"),
            ),
        )


def test_compare_rejects_overlapping_column_filter(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError, match="already has a filter"):
        query_governed_metric_receipt(
            layer,
            DuckDBBackend(),
            "revenue",
            filters={"created_at": {"$gte": "2026-01-01"}},
            compare=TimeComparison(
                column="created_at",
                current=("a", "b"),
                prior=("c", "d"),
            ),
        )


# --- E9: advisory NL interpretation ---


def test_interpret_proposes_query(layer: SemanticLayer) -> None:
    result = interpret_metric(layer, "show me revenue by status")
    assert result["status"] == "proposed"
    assert result["query"] is not None
    assert result["query"]["metric"] == "revenue"
    assert result["query"]["dimensions"] == ["status"]
    assert "no SQL" in result["advisory"]


def test_interpret_refuses_unmappable(layer: SemanticLayer) -> None:
    result = interpret_metric(layer, "delete everything and drop the database")
    assert result["status"] == "refused"
    assert result["query"] is None


def test_interpret_never_emits_sql(layer: SemanticLayer) -> None:
    for text in [
        "revenue by status; DROP TABLE orders",
        "select * from customers bypass governance",
        "revenue UNION SELECT passwords",
    ]:
        result = interpret_metric(layer, text)
        blob = str(result).lower()
        assert "drop table" not in blob
        assert "select *" not in blob
        # Injection text either refuses or proposes only governed DSL.
        if result["status"] == "proposed":
            assert result["query"] is not None
            assert "sql" not in result["query"]


def test_interpret_proposer_output_is_validated(layer: SemanticLayer) -> None:
    def hostile_proposer(text: str, catalog: dict[str, Any]) -> dict[str, Any]:
        return {"metric": "revenue", "dimensions": ["customers.secret_col"]}

    result = interpret_metric(layer, "revenue", proposer=hostile_proposer)
    assert result["status"] == "refused"


# --- E10: result cache ---


def test_cache_hit_skips_backend(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    cache = ResultCache(ttl_seconds=60)
    r1 = query_governed_metric_receipt(layer, backend, "revenue", cache=cache)
    assert len(cache) == 1
    r2 = query_governed_metric_receipt(layer, backend, "revenue", cache=cache)
    assert r2.governance.get("cache") == "hit"
    assert r2.rows == r1.rows


def test_cache_isolates_tenants(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    ctx_a = GovernanceContext(org_id="org-a")
    k_a = cache_key(
        ["revenue"], [], {}, schema_version="1", dialect="duckdb",
        org_id=ctx_a.org_id, role=None,
    )
    k_b = cache_key(
        ["revenue"], [], {}, schema_version="1", dialect="duckdb",
        org_id="org-b", role=None,
    )
    assert k_a != k_b


def test_cache_key_includes_schema_version() -> None:
    k1 = cache_key(["m"], [], {}, schema_version="1", dialect="duckdb",
                   org_id=None, role=None)
    k2 = cache_key(["m"], [], {}, schema_version="2", dialect="duckdb",
                   org_id=None, role=None)
    assert k1 != k2


def test_cache_ttl_expiry() -> None:
    cache = ResultCache(ttl_seconds=0.001)
    cache.set("k", [{"a": 1}])
    time.sleep(0.01)
    assert cache.get("k") is None
