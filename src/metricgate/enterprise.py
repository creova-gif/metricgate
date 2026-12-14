"""Optional enterprise (ee/) wiring.

Core code never imports ee/ statically — features resolve through importlib
so the Apache-2.0 core runs and tests cleanly with ee/ deleted.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from metricgate.errors import GovernanceError

if TYPE_CHECKING:
    from metricgate.schema import SemanticLayer


@dataclass(frozen=True)
class GovernanceContext:
    """Optional enterprise controls applied to a query."""

    org_id: str | None = None
    role: str | None = None
    max_result_bytes: int | None = None
    max_scanned_bytes: int | None = None


def _licensed() -> bool:
    try:
        mod = importlib.import_module("ee.license_check")
    except ImportError:
        return False
    return bool(mod.has_enterprise_license())


def apply_row_level_security(
    sql: str, layer: SemanticLayer, org_id: str, dialect: str
) -> str:
    """Inject tenant predicates via ee/. Requires a valid enterprise license."""
    if not _licensed():
        raise GovernanceError(
            "row-level security requires an enterprise license (SORVEX_LICENSE_KEY)"
        )
    rls = importlib.import_module("ee.rls")
    return str(rls.apply_rls(sql, layer, org_id=org_id, dialect=dialect))


def apply_column_policies(
    sql: str, layer: SemanticLayer, role: str, dialect: str
) -> str:
    """Rewrite projections per declared column policies for ``role``.

    Hide removes the column from the output entirely; mask replaces it with a
    literal. Requires an enterprise license.
    """
    if not _licensed():
        raise GovernanceError(
            "column policies require an enterprise license (SORVEX_LICENSE_KEY)"
        )
    mod = importlib.import_module("ee.column_policy")
    return str(mod.apply_column_policies(sql, layer, role=role, dialect=dialect))


def enforce_cost_budget(
    backend: object,
    sql: str,
    max_result_bytes: int,
    max_scanned_bytes: int | None,
) -> list[dict[str, object]]:
    """Execute under the ee/ cost circuit breaker. Requires a license."""
    if not _licensed():
        raise GovernanceError(
            "cost governance requires an enterprise license (SORVEX_LICENSE_KEY)"
        )
    cost = importlib.import_module("ee.cost")
    governor = cost.CostGovernor(
        max_result_bytes=max_result_bytes, max_scanned_bytes=max_scanned_bytes
    )
    return list(governor.execute(backend, sql))
