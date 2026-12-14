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

## Phase-2 delta (transport, identity, interpret, cache, audit)

| Threat | Vector | Control | Verified by |
|---|---|---|---|
| Spoofing | Bearer-token theft / replay on http transport | Constant-time comparison; token never logged; claims stamped per-request into a contextvar and cleared after; TLS delegated to deployment (documented) | `test_wave2.py`, `test_wave3.py` |
| Spoofing | Self-asserted tenant claims through tool arguments | Identity derives only from authenticated transport claims or server config (`METRICGATE_TOKEN_CLAIMS`, `METRICGATE_ORG_ID`); tool arguments carry no org/role | `test_wave3.py` |
| Information disclosure | Per-role column exposure (PII dims) | ee/ column policies (`hide`/`mask`) rewritten on the AST post-compile and re-verified through the same read-only gate | `test_wave3.py` |
| Elevation of privilege | Prompt injection through the NL interpret surface | interpret emits DSL only (never SQL); output is re-validated against metric/dimension/filter allowlists and refused on any undeclared reference | `test_wave4.py` |
| Information disclosure | Cross-tenant cache reads | Cache keys include schema version, dialect, org_id, and role — a tenant key can never hit another tenant's rows | `test_wave4.py` |
| Repudiation | Untraceable governed queries | Append-only JSONL audit log: metrics, filters, SQL, row count, governance applied, audit_id in every receipt | `test_wave1.py` |

### Residual risks (phase 2)

- Bearer tokens are static shared secrets — short TTL and rotation are
  deployment concerns; there is no per-request signing yet.
- The audit log may embed filter literals (including tenant-scoped values) —
  treat `METRICGATE_AUDIT_LOG` files as sensitive artifacts; local-only,
  no egress.
- `interpret` is advisory-only; a real LLM proposer is injected by the
  deployment, and its output is treated as untrusted input.
- Cache TTL is process-local; multi-replica deployments need an external
  store with the same key contract.
