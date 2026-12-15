<p align="center">
  <img src="docs/assets/metricgate-lockup.png" alt="MetricGate" width="380" />
</p>

<h3 align="center">Governed semantic layer and verified SQL compiler for AI agents.</h3>

<p align="center">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-%3E%3D3.12-DB2777" />
  <img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-3A424D" />
  <img alt="mypy: strict" src="https://img.shields.io/badge/mypy-strict-3A424D" />
  <a href="https://github.com/creova-gif/metricgate/actions"><img alt="CI" src="https://github.com/creova-gif/metricgate/actions/workflows/ci.yml/badge.svg" /></a>
</p>

AI agents shouldn't write SQL against your warehouse. MetricGate sits between
the agent and the database: metrics are **declared** in `metrics.yaml`, every
query is **compiled** to a sqlglot AST, and an independent verifier walks the
AST before anything executes — no DDL/DML, no unions or subqueries, no
unapproved joins, no dangerous functions. What the agent asks for is bounded;
what runs is provably read-only.

- **Spec Doc:** [MetricGate: Governed Semantic Layer & Verified SQL Compiler for AI Agents](https://docs.google.com/document/d/14GDOzHdHf280sDef7me7GMHKCIDbCiWZQqnz69G8GLE/edit?usp=drivesdk&ouid=110227624285917376281)
- **Roadmap:** [00 - Sorvex Labs](https://docs.google.com/document/d/1mg1C239N5HJAvd8HAl2oJxnJRkkxJv0Fdq8p9hslbyA/edit?usp=drivesdk&ouid=110227624285917376281)
- **License:** Open-core — Apache-2.0 outside `ee/` ([LICENSE](LICENSE));
  commercial, license-gated inside `ee/` ([ee/LICENSE](ee/LICENSE)).

## Install

```bash
pip install -e ".[dev,duckdb,mcp]"   # core + dev tools + DuckDB + MCP
# backend extras: postgres, bigquery
```

## Usage

Declare metrics in `metrics.yaml`, then compile + execute governed queries:

```python
from metricgate import DuckDBBackend, SemanticLayer, query_governed_metric

layer = SemanticLayer.from_yaml("metrics.yaml")
rows = query_governed_metric(
    layer,
    DuckDBBackend(),
    "revenue",
    dimensions=["status"],
    filters={"created_at": {"$gte": "2026-01-01"}},
    limit=100,
)
```

Every query is built as a sqlglot AST, re-verified read-only (no DDL/DML,
no unions/subqueries, table/column/function allowlists), and clamped to the
metric's `limit_max`. Enterprise row-level security and a bytes-scanned cost
circuit breaker live in `ee/` and activate with `SORVEX_LICENSE_KEY`.

### MCP server

Expose `governed_metric` to any MCP client over stdio:

```bash
METRICGATE_SCHEMA=metrics.yaml METRICGATE_DUCKDB=warehouse.duckdb metricgate-mcp
```

Or build the server programmatically with
`metricgate.mcp_server.create_server(layer, backend)`.

Agents can also self-serve: `list_governed_metrics` and
`describe_governed_metric` expose the declared catalog, and every
`governed_metric` call returns a `QueryReceipt` — rows plus the metric
definition, schema version, compiled SQL, and verification stamp.
`governed_metric` also accepts `metrics=[...]` for multi-metric requests and
a `compare` block for period-over-period results (`__prior`/`__delta`
columns). `interpret_metric_tool` maps free text to a *proposed* query —
advisory DSL only, never SQL — for clients that want a natural-language
front door.

### CLI + remote serving

```bash
metricgate check metrics.yaml                # lint the schema
metricgate sql metrics.yaml revenue --dim status --explain   # verified SQL dry-run

# shared team endpoint (streamable-http + bearer auth):
METRICGATE_SCHEMA=metrics.yaml METRICGATE_TOKEN=... metricgate-serve
```

Set `METRICGATE_AUDIT_LOG=/path/audit.jsonl` to append a structured record
(who, metric, filters, SQL, rows) to every governed call.

## Docs

| Document | Contents |
| --- | --- |
| [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) | STRIDE threat model → test coverage map |
| [docs/MOAT.md](docs/MOAT.md) + [moat_register.yaml](docs/strategy/moat_register.yaml) | Competitive moats, honest M0–M6 maturity gates |
| [docs/adr/0001-sqlglot-ast-compiler.md](docs/adr/0001-sqlglot-ast-compiler.md) | Why compile via AST instead of string templates |
| [docs/evaluation/EVALUATION_METHODOLOGY.md](docs/evaluation/EVALUATION_METHODOLOGY.md) | Benchmark tiers and claim rules |
| [SECURITY.md](SECURITY.md) | Vulnerability reporting, secrets/PII policy |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Setup, required checks, repo invariants |

## Verify

```bash
pytest                              # 107 tests incl. adversarial governance suite
mypy --strict src/ ee/ tests/
ruff check src/ ee/ tests/
python benchmarks/compile_bench.py  # synthetic-tier compile benchmark
python benchmarks/accuracy_eval.py  # seeded accuracy + attack-block eval
```
