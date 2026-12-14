# MetricGate Threat Model (STRIDE)

Scope: the metrics.yaml → sqlglot compiler → verified read-only SQL → governed
MCP tool path, plus the `ee/` row-level security and cost controls.

## Assets

- Tenant data behind declared models (`org_id`-scoped).
- Metric/business definitions (`metrics.yaml`) — integrity matters.
- Query integrity: agents must never mutate state or escape the allowlist.

## STRIDE analysis

| Threat | Vector | Control | Verified by |
|---|---|---|---|
| Spoofing | Agent impersonates a tenant (`org_id` forgery) | ee/ RLS predicates injected at AST level; caller identity supplied out-of-band, never from SQL text | `test_ee.py` |
| Tampering | DDL/DML smuggled into a metric request (DROP/UPDATE/INSERT/MERGE/TRUNCATE/ALTER/CREATE) | Single-statement SELECT-only verifier; `exp.DDL`/`exp.DML` forbidden-node walk | `test_governance.py` |
| Tampering | Semicolon stacking, comment-split statements, CTE-hidden writes | `sqlglot.parse` must yield exactly one SELECT; all descendants checked | `test_governance.py` |
| Information disclosure | UNION/INTERSECT/subquery exfiltration to undeclared tables | Union/set ops and subqueries are forbidden node types; every `exp.Table`/`exp.Column` must resolve against the model catalog | `test_governance.py` |
| Information disclosure | File/network escapes (`read_csv`, `ATTACH`, `PRAGMA`, `system()`) | Function allowlist + forbidden `Command`/`Attach`/`Pragma` nodes; `SELECT *` banned outside `COUNT(*)` | `test_governance.py` |
| Information disclosure | Cross-tenant reads via joins | RLS predicates applied to every rls-declared table the query touches, including joined tables | `test_ee.py` |
| Denial of service | Runaway scans / unbounded result sets | `limit_max` clamp on every compiled query; ee/ cost breaker (scanned-bytes dry-run + result-bytes abort) | `test_governance.py`, `test_ee.py` |
| Elevation of privilege | Querying undeclared dimensions, filters, metrics, or undeclared joins | Pydantic `extra="forbid"` schema; dimension/filter allowlists per metric; joins only via declared edges | `test_governance.py` |
| Repudiation | Silent query rewriting | Compiler output is re-verified before execution; RLS output re-verified after rewrite | `test_ee.py` |

## Residual risks

- Single-hop joins only (v1); multi-hop paths are rejected, not miscompiled.
- `max_scanned_bytes` pre-flight estimation requires a backend dry-run
  capability (BigQuery). DuckDB is protected post-flight only.
- ee/ license check is a format check, not cryptographic attestation —
  hardening is tracked in the moat register.
