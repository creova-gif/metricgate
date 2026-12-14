"""Append-only JSONL audit log for governed queries.

Every governed execution can emit one record (who, what, filters, SQL, rows
returned, bytes) so an auditor can replay what the agent asked and what ran.
Local-file only by default; never leaves the machine.

Configure via environment:

- METRICGATE_AUDIT_LOG: path to the JSONL file (unset = logging off)
- METRICGATE_AUDIT_STRICT=1: raise on write failure instead of degrading
"""

from __future__ import annotations

import json
import os
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from metricgate.errors import MetricGateError


class AuditError(MetricGateError):
    """Audit record could not be written in strict mode."""


class AuditLogger:
    """Append one JSON object per line to `path`."""

    def __init__(self, path: str | Path, *, strict: bool = False) -> None:
        self.path = Path(path)
        self.strict = strict

    @classmethod
    def from_env(cls) -> AuditLogger | None:
        """Build a logger from METRICGATE_AUDIT_LOG / METRICGATE_AUDIT_STRICT."""
        path = os.environ.get("METRICGATE_AUDIT_LOG")
        if not path:
            return None
        strict = os.environ.get("METRICGATE_AUDIT_STRICT", "") == "1"
        return cls(path, strict=strict)

    def record(self, entry: dict[str, Any]) -> str:
        """Append `entry` with an id + timestamp; return the audit id.

        Degrades to a warning on write failure unless strict mode is set.
        """
        audit_id = uuid.uuid4().hex
        line = json.dumps(
            {
                "audit_id": audit_id,
                "ts": datetime.now(UTC).isoformat(),
                **entry,
            },
            default=str,
        )
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError as exc:
            if self.strict:
                raise AuditError(
                    f"audit record not written to {self.path}: {exc}"
                ) from exc
            warnings.warn(
                f"metricgate: audit record not written to {self.path}: {exc}",
                stacklevel=2,
            )
        return audit_id
