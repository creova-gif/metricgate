# MetricGate: Governed Semantic Layer & Verified SQL Compiler for AI Agents

- **Full Spec:** [MetricGate: Governed Semantic Layer & Verified SQL Compiler for AI Agents](https://docs.google.com/document/d/14GDOzHdHf280sDef7me7GMHKCIDbCiWZQqnz69G8GLE/edit?usp=drivesdk&ouid=110227624285917376281)
- **Roadmap:** [00 - Sorvex Labs](https://docs.google.com/document/d/1mg1C239N5HJAvd8HAl2oJxnJRkkxJv0Fdq8p9hslbyA/edit?usp=drivesdk&ouid=110227624285917376281)

## Goal
Compile declarative YAML business metrics into sqlglot-verified, row-level-permissioned SQL exposed as an MCP tool for text/voice agents.

## Day 1–5 Quickstart
- [x] Define metrics.yaml schema + sqlglot AST compiler generating strictly read-only SQL
- [x] Write 20 adversarial pytest cases verifying SQL injection, DROP/UPDATE, and unapproved joins are blocked
- [x] Expose query_governed_metric as a 5-line MCP tool over DuckDB/Postgres/BigQuery
- [x] Add ee/ AST-injected Row-Level Security (org_id/role) and bytes-scanned cost circuit-breaker
