"""Cost circuit breaker for governed queries.

Two budgets:
- ``max_scanned_bytes``: pre-flight cap. Backends that expose a dry-run
  estimate (BigQuery: ``estimate_scanned_bytes``) are checked before any
  bytes are processed.
- ``max_result_bytes``: post-flight cap on serialized result size, enforced
  on every backend.
"""

from __future__ import annotations

import json
from typing import Any

from metricgate.errors import CostExceededError


class CostGovernor:
    def __init__(
        self,
        max_result_bytes: int,
        max_scanned_bytes: int | None = None,
    ) -> None:
        if max_result_bytes <= 0:
            raise ValueError("max_result_bytes must be positive")
        self.max_result_bytes = max_result_bytes
        self.max_scanned_bytes = max_scanned_bytes

    def execute(self, backend: Any, sql: str) -> list[dict[str, Any]]:
        if self.max_scanned_bytes is not None and hasattr(
            backend, "estimate_scanned_bytes"
        ):
            estimated = int(backend.estimate_scanned_bytes(sql))
            if estimated > self.max_scanned_bytes:
                raise CostExceededError(
                    f"estimated scan {estimated}B exceeds budget "
                    f"{self.max_scanned_bytes}B"
                )

        rows = list(backend.execute(sql))
        size = len(json.dumps(rows, default=str).encode())
        if size > self.max_result_bytes:
            raise CostExceededError(
                f"result size {size}B exceeds budget {self.max_result_bytes}B"
            )
        return rows
