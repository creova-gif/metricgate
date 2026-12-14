"""Wave-3 expansion tests: identity→RLS passthrough (E5) + column security (E7)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
import sqlglot

from metricgate.backends import DuckDBBackend
from metricgate.enterprise import GovernanceContext
from metricgate.errors import GovernanceError
from metricgate.identity import (
    CallerIdentity,
    current_identity,
    governance_from_identity,
)
from metricgate.schema import SemanticLayer
from metricgate.server_http import BearerAuthMiddleware, _claims_from_env
from metricgate.service import query_governed_metric_receipt

LICENSE = "svx_ent_" + "x" * 24


@pytest.fixture(autouse=True)
def _identity_reset() -> Any:
    token = current_identity.set(None)
    yield
    current_identity.reset(token)


@pytest.fixture()
def licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SORVEX_LICENSE_KEY", LICENSE)


# --- E5: verified identity drives governance ---


def test_identity_maps_to_governance() -> None:
    current_identity.set(CallerIdentity(org_id="org-a", role="analyst"))
    governance = governance_from_identity()
    assert governance == GovernanceContext(org_id="org-a", role="analyst")


def test_no_identity_means_no_governance() -> None:
    assert governance_from_identity() is None


def test_stamped_org_drives_rls(
    layer: SemanticLayer, backend: DuckDBBackend, licensed: None
) -> None:
    current_identity.set(CallerIdentity(org_id="org-a"))
    receipt = query_governed_metric_receipt(
        layer, backend, "revenue", governance=governance_from_identity()
    )
    assert receipt.governance["org_id"] == "org-a"
    assert "org_id = 'org-a'" in receipt.sql
    assert sum(r["revenue"] for r in receipt.rows) == 150.0


# --- E5: http middleware stamps identity per request ---


class _ProbeApp:
    def __init__(self) -> None:
        self.seen: Any = "unset"

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        self.seen = current_identity.get()
        await send(
            {"type": "http.response.start", "status": 200, "headers": []}
        )
        await send({"type": "http.response.body", "body": b"ok"})


def _call(middleware: BearerAuthMiddleware, auth: str) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b""}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "headers": [(b"authorization", auth.encode())] if auth else [],
    }
    asyncio.run(middleware(scope, receive, send))
    return sent


def test_middleware_stamps_identity() -> None:
    probe = _ProbeApp()
    mw = BearerAuthMiddleware(
        probe, {"tok-a": CallerIdentity(org_id="org-a", role="support")}
    )
    sent = _call(mw, "Bearer tok-a")
    assert sent[0]["status"] == 200
    assert probe.seen == CallerIdentity(org_id="org-a", role="support")


def test_middleware_clears_identity_after_request() -> None:
    probe = _ProbeApp()
    mw = BearerAuthMiddleware(probe, {"tok-a": CallerIdentity(org_id="org-a")})
    _call(mw, "Bearer tok-a")
    assert current_identity.get() is None


def test_middleware_rejects_unknown_and_claimless() -> None:
    probe = _ProbeApp()
    mw = BearerAuthMiddleware(probe, {"tok-a": CallerIdentity(org_id="org-a")})
    assert _call(mw, "Bearer wrong")[0]["status"] == 401
    assert _call(mw, "")[0]["status"] == 401
    assert probe.seen == "unset"


def test_claims_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("METRICGATE_TOKEN", raising=False)
    monkeypatch.setenv(
        "METRICGATE_TOKEN_CLAIMS",
        '{"t1": {"org_id": "org-a", "role": "support"}, "t2": {}}',
    )
    claims = _claims_from_env()
    assert claims["t1"] == CallerIdentity(org_id="org-a", role="support")
    assert claims["t2"] == CallerIdentity()


# --- E7: column-level security ---


def test_mask_replaces_projection(
    layer: SemanticLayer, backend: DuckDBBackend, licensed: None
) -> None:
    receipt = query_governed_metric_receipt(
        layer,
        backend,
        "revenue_by_customer",
        dimensions=["customers.name", "customers.segment"],
        governance=GovernanceContext(role="support"),
    )
    assert "[redacted]" in receipt.sql
    # No projection reads the raw column (GROUP BY may still reference it).
    ast = sqlglot.parse_one(receipt.sql, dialect="duckdb")
    for projection in ast.expressions:
        assert "customers.name" not in projection.sql(dialect="duckdb")
    assert all(r["name"] == "[redacted]" for r in receipt.rows)
    # Segment is untouched for the support role.
    assert {r["segment"] for r in receipt.rows} == {"enterprise", "smb"}


def test_hide_drops_projection(
    layer: SemanticLayer, backend: DuckDBBackend, licensed: None
) -> None:
    receipt = query_governed_metric_receipt(
        layer,
        backend,
        "revenue_by_customer",
        dimensions=["customers.name", "customers.segment"],
        governance=GovernanceContext(role="intern"),
    )
    ast = sqlglot.parse_one(receipt.sql, dialect="duckdb")
    projected = {e.alias_or_name for e in ast.expressions}
    assert "segment" not in projected
    assert "name" in projected


def test_role_without_policies_leaves_sql_unchanged(
    layer: SemanticLayer, backend: DuckDBBackend, licensed: None
) -> None:
    plain = query_governed_metric_receipt(
        layer, backend, "revenue_by_customer"
    )
    governed = query_governed_metric_receipt(
        layer,
        backend,
        "revenue_by_customer",
        governance=GovernanceContext(role="admin"),
    )
    assert governed.sql == plain.sql


def test_column_policy_requires_license(
    layer: SemanticLayer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SORVEX_LICENSE_KEY", raising=False)
    with pytest.raises(GovernanceError, match="enterprise license"):
        query_governed_metric_receipt(
            layer,
            DuckDBBackend(),
            "revenue_by_customer",
            governance=GovernanceContext(role="support"),
        )


def test_policy_column_must_be_declared() -> None:
    import yaml

    bad = {
        "version": "1",
        "models": [
            {
                "name": "m",
                "table": "m",
                "columns": ["a"],
                "policies": [{"column": "ghost", "role": "r", "action": "hide"}],
            }
        ],
        "metrics": [
            {
                "name": "x",
                "model": "m",
                "measure": {"type": "count"},
            }
        ],
    }
    with pytest.raises(Exception, match="not declared"):
        SemanticLayer.model_validate(yaml.safe_load(yaml.dump(bad)))
