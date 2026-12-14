# metricgate — Execution Checklist

- [x] Define metrics.yaml schema + sqlglot AST compiler generating strictly read-only SQL
- [x] Write 20 adversarial pytest cases verifying SQL injection, DROP/UPDATE, and unapproved joins are blocked
- [x] Expose query_governed_metric as a 5-line MCP tool over DuckDB/Postgres/BigQuery
- [x] Add ee/ AST-injected Row-Level Security (org_id/role) and bytes-scanned cost circuit-breaker
