# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
