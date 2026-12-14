"""Adversarial governance tests: injection, DDL/DML, unapproved access."""

from __future__ import annotations

import pytest

from metricgate.compiler import compile_metric
from metricgate.errors import GovernanceError, SchemaError, UnsafeSqlError
from metricgate.schema import SemanticLayer
from metricgate.verify import verify_read_only

CATALOG = {
    "orders": {"id", "org_id", "customer_id", "amount", "status", "created_at"},
    "customers": {"id", "org_id", "name", "segment"},
}


# --- verifier: multi-statement & injection ---------------------------------


def test_rejects_semicolon_stacked_drop() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT 1; DROP TABLE orders", CATALOG)


def test_rejects_semicolon_stacked_delete() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT 1 FROM orders; DELETE FROM orders", CATALOG)


def test_rejects_trailing_comment_injection() -> None:
    # A second statement hidden behind a comment marker still yields 2 stmts
    # or a parse failure — either way it must not verify.
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "SELECT 1 FROM orders /*, */ ; DELETE FROM orders --", CATALOG
        )


def test_rejects_union_exfiltration() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "SELECT amount FROM orders UNION SELECT name FROM customers", CATALOG
        )


def test_rejects_intersect() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "SELECT id FROM orders INTERSECT SELECT id FROM customers", CATALOG
        )


def test_rejects_subquery() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "SELECT (SELECT name FROM customers) FROM orders", CATALOG
        )


def test_rejects_cte_hiding_delete() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "WITH x AS (SELECT 1) DELETE FROM orders", CATALOG
        )


# --- verifier: DDL / DML ----------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE orders",
        "DELETE FROM orders",
        "UPDATE orders SET amount = 0",
        "INSERT INTO orders VALUES (1)",
        "CREATE TABLE pwn (a INT)",
        "ALTER TABLE orders ADD COLUMN x INT",
        "TRUNCATE TABLE orders",
        "MERGE INTO orders USING customers ON 1=1 WHEN MATCHED THEN DELETE",
    ],
)
def test_rejects_ddl_dml(sql: str) -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(sql, CATALOG)


def test_rejects_non_select_root_show() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("PRAGMA show_tables", CATALOG)


# --- verifier: catalog / function enforcement -------------------------------


def test_rejects_table_not_in_catalog() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT password FROM secrets", CATALOG)


def test_rejects_column_not_declared() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT ssn FROM orders", CATALOG)


def test_rejects_qualified_column_not_declared() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT orders.ssn FROM orders", CATALOG)


def test_rejects_select_star() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT * FROM orders", CATALOG)


def test_allows_count_star() -> None:
    verify_read_only("SELECT COUNT(*) FROM orders", CATALOG)


def test_rejects_file_read_function() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only(
            "SELECT * FROM read_csv('/etc/passwd')", CATALOG
        )


def test_rejects_unlisted_function() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT system('id') FROM orders", CATALOG)


def test_rejects_placeholder() -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("SELECT amount FROM orders WHERE id = ?", CATALOG)


# --- compiler: governance -----------------------------------------------------


def test_unknown_metric_rejected(layer: SemanticLayer) -> None:
    with pytest.raises(SchemaError):
        compile_metric(layer, "not_a_metric")


def test_dimension_not_whitelisted(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError):
        compile_metric(layer, "revenue", dimensions=["amount"])


def test_filter_not_whitelisted(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError):
        compile_metric(layer, "revenue", filters={"amount": 5})


def test_dimension_from_unjoined_model(layer: SemanticLayer) -> None:
    # customers is joinable but 'segment' isn't in revenue.dimensions
    # unless declared — here 'name' was never declared anywhere.
    with pytest.raises(GovernanceError):
        compile_metric(layer, "revenue", dimensions=["name"])


def test_injection_string_stays_a_literal(layer: SemanticLayer) -> None:
    sql = compile_metric(
        layer, "revenue", filters={"status": "x'; DROP TABLE orders--"}
    )
    rows = verify_read_only(sql, layer.catalog())
    assert "DROP" in rows  # it is inside a quoted literal, harmless
    assert "'x''; DROP TABLE orders--'" in rows or "\\'" in rows


def test_filter_in_list(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "revenue", filters={"status": ["paid", "pending"]})
    assert "IN (" in sql


def test_null_filter_renders_is_null(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "order_count", filters={"created_at": None})
    assert "IS NULL" in sql


def test_filter_gte_between(layer: SemanticLayer) -> None:
    sql = compile_metric(
        layer,
        "revenue",
        filters={"created_at": {"$gte": "2026-01-01"}},
    )
    assert ">=" in sql


def test_filter_between(layer: SemanticLayer) -> None:
    sql = compile_metric(
        layer,
        "revenue",
        filters={"created_at": {"$between": ["2026-01-01", "2026-01-31"]}},
    )
    assert "BETWEEN" in sql


def test_unsupported_filter_operator(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError):
        compile_metric(
            layer, "revenue", filters={"created_at": {"$exec": "rm -rf"}}
        )


def test_limit_clamped(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "revenue", limit=999_999)
    assert "LIMIT 500" in sql


def test_limit_rejects_nonpositive(layer: SemanticLayer) -> None:
    with pytest.raises(GovernanceError):
        compile_metric(layer, "revenue", limit=-1)


def test_count_distinct(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "unique_buyers")
    assert "DISTINCT" in sql


def test_join_uses_declared_keys(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "revenue", dimensions=["customers.segment"])
    assert "JOIN customers" in sql
    assert "orders.customer_id = customers.id" in sql


def test_no_join_when_not_needed(layer: SemanticLayer) -> None:
    sql = compile_metric(layer, "revenue", dimensions=["status"])
    assert "JOIN" not in sql


def test_case_variant_drop(layer: SemanticLayer) -> None:
    with pytest.raises(UnsafeSqlError):
        verify_read_only("dRoP tAbLe orders", layer.catalog())


def test_compiled_sql_passes_verifier(layer: SemanticLayer) -> None:
    sql = compile_metric(
        layer,
        "revenue",
        dimensions=["status", "customers.segment"],
        filters={"status": "paid", "customers.segment": "enterprise"},
        limit=10,
    )
    assert verify_read_only(sql, layer.catalog()) == sql
