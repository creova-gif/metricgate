# metricgate — Execution Checklist

- [x] Define metrics.yaml schema + sqlglot AST compiler generating strictly read-only SQL
- [x] Write 20 adversarial pytest cases verifying SQL injection, DROP/UPDATE, and unapproved joins are blocked
- [x] Expose query_governed_metric as a 5-line MCP tool over DuckDB/Postgres/BigQuery
- [x] Add ee/ AST-injected Row-Level Security (org_id/role) and bytes-scanned cost circuit-breaker

## Phase 2 — CEO-review scope expansion (docs/plans/2026-12-14-phase-2-expansion.md)

- [x] E1 discovery tools (list_metrics / describe_metric + MCP surface)
- [x] E2 evidence envelope (QueryReceipt) + append-only audit log
- [x] E3 real Postgres + BigQuery adapters (injectable clients, dialect coverage)
- [x] E4 streamable-http transport + bearer auth (metricgate-serve)
- [x] E5 verified caller identity -> RLS (per-request claims, never self-asserted)
- [x] E6 seeded accuracy eval harness (benchmarks/accuracy_eval.py, synthetic tier)
- [x] E7 column-level security (ee/ hide/mask AST rewrite)
- [x] E8 multi-metric queries + period-over-period comparison
- [x] E9 advisory NL -> DSL interpret (never SQL, re-validated)
- [x] E10 TTL result cache (tenant/schema-version isolated keys)
- [x] E11 delight CLI (metricgate check/metrics/describe/sql --explain)
- [x] T12 docs: THREAT_MODEL phase-2 delta, moat_register M3, README, CHANGELOG
