# ADR 0001: sqlglot AST compiler with an independent read-only verifier

## Status

Accepted (2026-12-13)

## Context

MetricGate compiles declarative `metrics.yaml` into SQL for AI agents. The
core security property — *agents can never mutate state or read outside the
declared semantic layer* — cannot rest on string templating or prompt
discipline.

## Decision

1. **Build queries as sqlglot ASTs** (`compiler.py`), never f-strings. Filter
   literals go through `exp.convert`, so adversarial strings stay quoted
   literals.
2. **Re-verify compiled output** with an independent pass (`verify.py`) that
   re-parses the rendered SQL and walks every node: exactly one statement,
   `SELECT` root, no DDL/DML/set-ops/subqueries/commands/placeholders, table
   and column catalog enforcement, function-name allowlist, `*` only inside
   `COUNT(*)`.
3. **Governance is schema-driven**: dimensions, filters, and joins are
   allowlists on each metric; joins resolve only through declared edges
   (`Model.joins`). Unknown anything is a `GovernanceError`/`SchemaError`.
4. **Enterprise controls are AST rewrites too**: `ee/rls.py` injects tenant
   predicates on the AST and re-verifies; `ee/` is imported dynamically so the
   Apache-2.0 core passes all tests with `ee/` deleted.
5. **Cost governance**: result-bytes abort on all backends + scanned-bytes
   dry-run where the backend supports it (BigQuery).

## Consequences

- Every new query shape must extend the allowlists, not bypass them — slow is
  the point.
- sqlglot is a hard dependency; its stub typing quirks are contained behind
  our `errors.py`/`verify.py` surface.
- Postgres/BigQuery dialects come free via `dialect=`; only DuckDB ships
  in-tree today.
