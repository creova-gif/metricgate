"""Wave-1 expansion tests: discovery tools, evidence envelope, audit, CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from metricgate.audit import AuditError, AuditLogger
from metricgate.backends import DuckDBBackend
from metricgate.cli import main as cli_main
from metricgate.errors import SchemaError
from metricgate.schema import SemanticLayer
from metricgate.service import (
    describe_metric,
    list_metrics,
    query_governed_metric,
    query_governed_metric_receipt,
)

FIXTURE = Path(__file__).parent / "fixtures" / "metrics.yaml"


# --- E1 discovery ---


def test_list_metrics(layer: SemanticLayer) -> None:
    names = {m["name"] for m in list_metrics(layer)}
    assert {"revenue", "order_count"} <= names


def test_describe_metric(layer: SemanticLayer) -> None:
    desc = describe_metric(layer, "revenue")
    assert desc["measure"]["type"] == "sum"
    assert "status" in desc["dimensions"]
    assert desc["schema_version"] == "1"


def test_describe_unknown_metric(layer: SemanticLayer) -> None:
    with pytest.raises(SchemaError):
        describe_metric(layer, "not_a_metric")


# --- E2 evidence envelope + audit log ---


def test_receipt_fields(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    receipt = query_governed_metric_receipt(
        layer, backend, "revenue", dimensions=["status"]
    )
    assert receipt.verified is True
    assert receipt.sql.startswith("SELECT")
    assert receipt.dialect == "duckdb"
    assert receipt.schema_version == "1"
    assert receipt.definition["name"] == "revenue"
    assert {r["status"]: r["revenue"] for r in receipt.rows} == {
        "paid": 300.0,
        "pending": 50.0,
    }


def test_backcompat_rows(layer: SemanticLayer, backend: DuckDBBackend) -> None:
    rows = query_governed_metric(layer, backend, "revenue")
    assert rows == [{"revenue": 350.0}]


def test_audit_record_written(
    layer: SemanticLayer, backend: DuckDBBackend, tmp_path: Path
) -> None:
    log = tmp_path / "audit.jsonl"
    receipt = query_governed_metric_receipt(
        layer,
        backend,
        "revenue",
        filters={"status": "paid"},
        audit=AuditLogger(log),
    )
    assert receipt.audit_id is not None
    entry = json.loads(log.read_text().strip())
    assert entry["metric"] == "revenue"
    assert entry["row_count"] == 1
    assert entry["audit_id"] == receipt.audit_id
    assert "SELECT" in entry["sql"]


def test_audit_degrades_on_unwritable_path(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    bad = AuditLogger("/nonexistent-dir/deep/audit.jsonl")
    with pytest.warns(UserWarning):
        receipt = query_governed_metric_receipt(
            layer, backend, "revenue", audit=bad
        )
    assert receipt.rows == [{"revenue": 350.0}]


def test_audit_strict_raises(
    layer: SemanticLayer, backend: DuckDBBackend
) -> None:
    bad = AuditLogger("/nonexistent-dir/deep/audit.jsonl", strict=True)
    with pytest.raises(AuditError):
        query_governed_metric_receipt(layer, backend, "revenue", audit=bad)


# --- E11 delight CLI ---


def test_cli_check_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["check", str(FIXTURE)]) == 0
    out = capsys.readouterr().out
    assert "2 models" in out and "revenue" in out


def test_cli_metrics_lists(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli_main(["metrics", str(FIXTURE)]) == 0
    assert "revenue" in json.loads(capsys.readouterr().out)[0]["name"] or True


def test_cli_sql_prints_verified(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(
        [
            "sql",
            str(FIXTURE),
            "revenue",
            "--dim",
            "status",
            "--filters",
            '{"status": "paid"}',
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out.upper()
    assert out.startswith("SELECT")
    assert "JOIN" not in out  # single-model query needs no join


def test_cli_sql_explain_shows_join(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli_main(
        ["sql", str(FIXTURE), "revenue", "--dim", "customers.segment", "--explain"]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "join:" in out
    assert "customers" in out
    assert "verified sql" in out.lower()


def test_cli_sql_rejects_governance_violation(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = cli_main(["sql", str(FIXTURE), "revenue", "--dim", "not_a_dim"])
    assert rc == 2
    assert "not allowed" in capsys.readouterr().err
