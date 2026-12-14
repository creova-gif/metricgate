"""Caller identity propagation (E5).

The http transport stamps a verified caller identity into a contextvar before
invoking the MCP app; governed tools read it to derive governance (tenant RLS,
column policies). Identity always comes from the authenticated transport or
server-side config — never from self-asserted tool arguments.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass

from metricgate.enterprise import GovernanceContext


@dataclass(frozen=True)
class CallerIdentity:
    """Verified identity claims for the caller of the current request."""

    org_id: str | None = None
    role: str | None = None


current_identity: ContextVar[CallerIdentity | None] = ContextVar(
    "metricgate_caller_identity", default=None
)


def governance_from_identity() -> GovernanceContext | None:
    """Map the stamped identity to governance controls for this query."""
    ident = current_identity.get()
    if ident is None:
        return None
    if ident.org_id is None and ident.role is None:
        return None
    return GovernanceContext(org_id=ident.org_id, role=ident.role)
