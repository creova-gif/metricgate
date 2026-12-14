# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Discovery tools: `list_metrics`/`describe_metric` service APIs and
  `list_governed_metrics`/`describe_governed_metric` MCP tools.
- Evidence envelope: `query_governed_metric_receipt` returns a `QueryReceipt`
  (metric definition, schema version, compiled SQL, verification stamp) and
  `governed_metric` now returns it. `query_governed_metric` keeps returning
  raw rows for back-compat.
- Append-only JSONL audit log (`metricgate.audit.AuditLogger`; env:
  `METRICGATE_AUDIT_LOG`, `METRICGATE_AUDIT_STRICT`).
- `metricgate` CLI: `check` (schema lint + optional live-DuckDB check),
  `metrics`, `describe`, `sql` (verified SQL dry-run) with `--explain`.
- Real Postgres + BigQuery adapter coverage: injectable connections/clients,
  dialect render tests, BigQuery dry-run cost estimate.
- `metricgate-serve`: streamable-http MCP transport with constant-time
  bearer-token auth (`METRICGATE_TOKEN` required; `metricgate[serve]` extra).
- Identity passthrough (E5): `METRICGATE_TOKEN_CLAIMS` maps each bearer token
  to verified `{org_id, role}` claims; the auth middleware stamps them into a
  per-request identity that drives ee/ RLS and column policies. Identity is
  never self-asserted through tool arguments. Stdio deployments can pin a
  single-tenant identity via `METRICGATE_ORG_ID` / `METRICGATE_ROLE`.
- Column-level security (E7, ee/): `policies` on schema models —
  `hide` drops the column from output, `mask` replaces it with a literal;
  enforced by AST rewrite and re-verified through the read-only gate.
- Multi-metric queries (E8): `metrics=[...]` on one governed request over a
  shared base model with intersection-governed dimensions/filters.
- Time intelligence (E8): `compare` runs the governed query over two declared
  date ranges and merges results with `__prior`/`__delta` columns.
- Advisory NL interpretation (E9): `interpret` maps free text to a validated
  `MetricQuery` proposal — DSL only, never SQL — via an injectable LLM
  proposer or the deterministic keyword fallback.
- TTL result cache (E10): `ResultCache` keyed by metric set, dimensions,
  filters, schema version, dialect, and caller identity.
- Seeded accuracy eval (E6): `benchmarks/accuracy_eval.py` reports compile
  accuracy + attack-block rate vs a raw-passthrough baseline
  (`benchmarks/results/accuracy_eval.json`, synthetic tier).

## [0.1.0] - 2026-12-14

### Added
- `metrics.yaml` schema (Pydantic v2): models, declared join edges, metrics,
  measures, and dimension/filter allowlists (`src/metricgate/schema.py`).
- Verified SQL compiler: metric requests compile to a sqlglot AST, then pass an
  independent read-only verifier before reaching a backend
  (`src/metricgate/compiler.py`, `src/metricgate/verify.py`).
- Backends: DuckDB in-tree; Postgres and BigQuery adapters behind optional
  extras (`src/metricgate/backends.py`).
- `governed_metric` MCP tool over stdio via `metricgate-mcp` or
  `metricgate.mcp_server.create_server` (`src/metricgate/mcp_server.py`).
- Enterprise extensions under `ee/` (license-gated): AST-injected row-level
  security and a bytes-scanned cost circuit breaker. Core passes all tests
  with `ee/` removed.
- Adversarial governance test suite (30+ cases: injection, DDL/DML smuggling,
  union/subquery exfiltration, unapproved joins, DuckDB escape hatches).
- Reproducible synthetic-tier compile benchmark (`benchmarks/compile_bench.py`).
- Docs: threat model (STRIDE), moat register with honest M0–M6 gates,
  ADR-0001 (sqlglot AST compiler), evaluation methodology.
