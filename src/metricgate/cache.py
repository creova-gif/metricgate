"""TTL result cache for governed queries (E10).

Keys must include every input that changes the result: metric set,
dimensions, filters, schema version, dialect, and the caller's governance
identity (org/role) — a tenant miss must never see another tenant's rows.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Hashable
from typing import Any

from metricgate.backends import Rows


class ResultCache:
    """Bounded TTL cache; oldest entries evict first."""

    def __init__(self, ttl_seconds: float = 300, max_entries: int = 512) -> None:
        if ttl_seconds <= 0 or max_entries <= 0:
            raise ValueError("ttl_seconds and max_entries must be positive")
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._entries: OrderedDict[Hashable, tuple[float, Rows]] = OrderedDict()

    def get(self, key: Hashable) -> Rows | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires, rows = entry
        if time.monotonic() > expires:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return rows

    def set(self, key: Hashable, rows: Rows) -> None:
        self._entries[key] = (time.monotonic() + self.ttl_seconds, rows)
        self._entries.move_to_end(key)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def __len__(self) -> int:
        return len(self._entries)


def cache_key(
    metric_names: list[str],
    dimensions: list[str],
    filters: dict[str, Any],
    *,
    schema_version: str,
    dialect: str,
    org_id: str | None,
    role: str | None,
    period: tuple[str, str] | None = None,
) -> tuple[Hashable, ...]:
    """Build the isolation-safe cache key for one governed request."""
    return (
        tuple(metric_names),
        tuple(dimensions),
        repr(sorted(filters.items(), key=lambda kv: kv[0])),
        schema_version,
        dialect,
        org_id or "",
        role or "",
        period or (),
    )
