# MetricGate Phase 2 — Working Plan (SCOPE EXPANSION)

Branch: main | Mode: SCOPE EXPANSION (explicit user choice)
Reviewed by: /plan-ceo-review on 2026-12-14
Base: initial release (0.1.0) — verified compiler, `governed_metric` MCP tool
(stdio), DuckDB backend, ee/ RLS + cost breaker, 57 tests.

## Premise

The governed-semantic-layer-for-agents space (Cube, dbt Semantic
Layer/MetricFlow, Malloy, AtScale, Honeydew) converged on: discrete discovery
tools, caller-identity passthrough, definition citation, remote transport with
auth. MetricGate's counter-position is governance-as-*proof* (independently
re-verified read-only AST + public adversarial corpus) — but Phase 1 can't be
adopted: no discovery, no remote transport, no audit trail, stub backends.

**10x vision:** MetricGate is the governed data gateway for agents —
discover → compile → verify → execute → cite → audit, on any warehouse, in any
deployment, with evidence an auditor can replay.

**Platonic ideal:** an agent in any framework asks "what can I measure?",
receives governed definitions, calls a metric with its own identity, and every
answer carries a verifiable receipt — while a data engineer can diff the exact
compiled SQL and an auditor replays a signed query log.

## Aggregate risk note (recorded, not re-litigated)

All 11 proposals were accepted, including two flagged high-risk: **E9** puts an
LLM inside the trust boundary (MetricGate's differentiation is deterministic
verification — the NL layer must be provably advisory: it may only *propose*
metric/filter DSL that the same deterministic path then governs; it must never
emit SQL). **E10** (cache) is XL and speculative before traffic exists; it is
sequenced last and is the first cut candidate if capacity tightens.

## Accepted scope (11/11)

### Wave 1 — adoption core (S/M, low risk)
- **E1** `list_metrics` + `describe_metric` MCP tools over `SemanticLayer`.
- **E2** Evidence envelope: every `governed_metric` result carries the metric
  definition, schema/metric version, compiled SQL, and verification stamp;
  append-only JSONL audit log (`audit/`, configurable path, off-switch).
- **E11** Delight CLI: `metricgate check` (lint metrics.yaml vs live schema),
  `metricgate sql` (print verified SQL, no execution), `--explain` (joins,
  verifications, RLS rewrites applied).

### Wave 2 — production deployment (M, medium risk)
- **E3** Real Postgres (psycopg) + BigQuery adapters with integration tests
  (dockerized PG in CI; BQ via dry-run/emulator).
- **E4** Remote MCP transport (streamable-http) + bearer-token auth; deployment
  docs; threat-model update for the new attack surface.

### Wave 3 — enterprise depth (M, medium risk)
- **E5** Caller identity → RLS: identity claims from E4 auth (or tool args on
  stdio) drive `ee/rls.py` injection per tenant.
- **E7** Column-level security in `ee/`: per-role column hide/mask policies in
  metrics.yaml, enforced via AST rewrite + re-verification.

### Wave 4 — proof + advanced capability (M–XL, highest risk)
- **E6** Accuracy eval: seeded task suite scoring compile accuracy +
  blocked-attack rate vs a raw text-to-SQL baseline, under
  `benchmarks/` per `docs/evaluation/EVALUATION_METHODOLOGY.md` (moves Process
  Power M2→M3 only if reproducible).
- **E8** Multi-metric queries + time intelligence (period-over-period, rolling
  windows) in schema + compiler.
- **E9** NL front door: LLM maps a natural-language request to metric/filter
  DSL, then the *unchanged* deterministic compile+verify path governs it.
  Advisory only; its own adversarial eval; clearly labeled non-deterministic.
- **E10** Result cache keyed by (metric, dims, filters, schema version, tenant)
  + optional pre-agg rollups. Sequenced last; first cut if capacity tightens.

## Architecture (delta)

```
                    ┌──────────────┐
   agent ──MCP──►   │ tool surface │  governed_metric | list_metrics |
 (stdio or http)    │              │  describe_metric | (NL: interpret_metric)
                    └─────┬────────┘
                          │ E9: NL→DSL proposal only (advisory)
                    ┌─────▼────────┐    E5/E7: identity→RLS/column
                    │   compile    │──► ee/ policy rewrite ──► re-verify
                    │  (sqlglot)   │
                    └─────┬────────┘
                    ┌─────▼────────┐
                    │ verify (AST) │  unchanged gate; all output re-verified
                    └─────┬────────┘
              ┌───────────┼─────────────┐
              ▼           ▼             ▼
         ┌────────┐  ┌──────────┐  ┌───────────┐
         │ DuckDB │  │ Postgres │  │ BigQuery  │   E3 adapters
         └────────┘  └──────────┘  └───────────┘
                          │
                    ┌─────▼────────┐
                    │ envelope+audit│  E2: definition, version, SQL, stamp;
                    └──────────────┘     append-only query log
```

## Error & rescue map (new codepaths)

| Codepath | Failure | Rescue | User sees |
|---|---|---|---|
| list/describe tools | unknown metric name | `GovernanceError` | clear "not declared" |
| evidence envelope | audit log unwritable | warn + continue (config: strict mode fails) | degraded notice |
| Postgres adapter | connection/driver error | backend error w/ context | connection failure |
| BigQuery adapter | dry-run/job error | backend error w/ context | provider failure |
| http transport + auth | missing/invalid token | 401 before any compile | unauthorized |
| identity→RLS | missing tenant claim | refuse query (fail-closed) | governance denial |
| column masking | policy for unknown column | schema lint error at load | config error |
| NL interpret | malformed DSL proposal | deterministic reject; no SQL emitted | interpret failure |
| cache | stale entry / bad key | schema-version in key + TTL | fresh result |

## Threat model delta (docs/THREAT_MODEL.md update required)

- HTTP transport adds bearer-token auth surface → token theft, replay;
  mitigations: TLS assumed (deploy note), short TTL, no token logging.
- Identity claims are *asserted* by the client → only trust signed claims from
  E4 auth; stdio callers are single-tenant (documented).
- NL front door is prompt-injection surface → input is treated as untrusted;
  output is DSL only (never SQL), still hits the same verifier.
- Audit log contains compiled SQL → may embed filter literals; documented as
  sensitive artifact, local-only default, no network egress.

## Tests to add

- E1: discovery tool shape + unknown-metric denial tests.
- E2: envelope fields present; audit record written; strict-mode failure test.
- E3: Postgres integration (docker), BQ dry-run path; dialect render tests.
- E4: auth accepts/rejects; transport e2e; token never logged.
- E5: org-a/org-b isolation through the full tool path (extends test_ee).
- E7: hidden column absent from output; masked column masked; deny-list cols
  unqueryable.
- E6: seeded eval harness + report; baseline comparison recorded.
- E8: multi-metric and PoP compile tests + governance re-checks.
- E9: adversarial NL cases (injection attempts producing only governed DSL or
  refusal); deterministic verifier still gates output.
- E10: cache-hit correctness, schema-version invalidation, tenant isolation.

## Tasks (implementation order)

- T1 (P1) E1 discovery tools — `src/metricgate/mcp_server.py`, service API
- T2 (P1) E2 evidence envelope + audit log — `service.py`, new `audit.py`
- T3 (P1) E11 `metricgate` CLI — new `cli.py`, console script
- T4 (P1) E3 Postgres + BigQuery adapters + CI service container
- T5 (P1) E4 streamable-http + bearer auth — `mcp_server.py`, `server_http.py`
- T6 (P2) E5 identity → ee/rls passthrough
- T7 (P2) E7 column policy in schema + ee rewrite
- T8 (P2) E6 accuracy eval harness — `benchmarks/accuracy_eval.py`
- T9 (P3) E8 multi-metric + time intelligence
- T10 (P3) E9 NL interpret tool (advisory-only contract)
- T11 (P3) E10 cache layer (cut-first candidate)
- T12 (P1) Update THREAT_MODEL.md, README, CHANGELOG, moat_register (post-E6)

## NOT in scope

- None — every proposal was accepted. Deferred risk items are sequenced, not
  dropped: E10 is the designated first-cut if capacity tightens; E9 is
  constrained to advisory-only output by design contract.

## What already exists (reused)

- `service.py:query_governed_metric` — the one governed path; all new tools
  route through it.
- `verify.py` — unchanged gate; all new surfaces still pass through it.
- `ee/rls.py`, `ee/cost.py` — injection + cost breaker; E5/E7 extend them.
- `schema.py` allowlists — discovery and column-policy enforcement reuse them.

## 0I Temporal interrogation

- HOUR 1 (foundations): implementer needs the wave order above; E1/E2/E11 are
  pure additive surface over existing `SemanticLayer` + `query_governed_metric`
  — no schema changes required.
- HOUR 2–3 (core logic): ambiguity — does the evidence envelope change
  `governed_metric`'s return type? Decision: new `QueryReceipt` envelope
  object; raw rows remain accessible as `receipt.rows` (back-compat shim keeps
  list-of-dicts callers working via deprecation).
- HOUR 4–5 (integration): surprise — mcp 2.x streamable-http needs an ASGI
  mount (starlette/uvicorn); auth middleware must reject before tool
  registration leaks nothing sensitive (tool list is public-by-design).
- HOUR 6+ (polish/tests): they'll wish they'd planned audit-log rotation,
  tenant-isolation tests through the full tool path, and a dockerized-PG CI
  service early — they're in the plan (T4, E5 tests).

## Review sections (strategy depth)

- **S1 Architecture:** additive tool surface over the single governed path
  keeps the trust boundary narrow; E9's NL layer sits *outside* it (proposal
  only). SPOF: audit log writes — mitigated by strict/degrade config.
  Rollback: each wave is a feature-flaggable, revertible commit series.
- **S2 Error & rescue:** mapped above; two CRITICAL-class contracts fixed —
  identity→RLS fails closed (missing claim = denial), NL interpreter can never
  emit SQL (type-level: returns DSL dict).
- **S3 Security:** new surface = HTTP auth, asserted identity claims, NL
  injection channel, audit-log sensitivity. All four get THREAT_MODEL.md rows
  (T12) before merge.
- **S4 Data/edge cases:** empty metric registry, huge dimension lists,
  oversized filters (clamp), audit-log unwritable mid-request, stale cache
  (E10: schema-version + tenant in key), concurrent http calls sharing backend
  (DuckDB single-connection: serialize or pool per-call connections — decided
  per-adapter at implementation).
- **S5 Quality:** reuse `query_governed_metric` as the single funnel; no
  parallel "fast path." New modules stay under the same mypy-strict bar.
- **S6 Tests:** adversarial corpus grows per wave (E5 tenant isolation, E7
  masked-column exfil attempts, E9 injection→DSL-only proofs). E6 supplies the
  measured-accuracy claim required for M3.
- **S7 Perf:** compile p50 ~204µs measured; envelope adds <1ms; cache deferred
  until E6 data justifies it.
- **S8 Observability:** audit log doubles as the ops stream; add counters
  (queries, denials, verifications) in the envelope release.
- **S9 Deploy:** waves ship behind version bumps; http transport is opt-in
  (`metricgate-mcp --http`); rollback = revert, zero data migrations.
- **S10 Trajectory:** opens the platform path (registry of metric packs,
  LookML/dbt import later). E9 kept advisory preserves the deterministic core
  for the 12-month vision.
- **S11 Design:** SKIPPED (no UI scope).

## Dream state delta

After this plan: MetricGate is a deployable governed gateway (discover →
compile → verify → execute → cite → audit) on the three declared backends with
enterprise identity enforcement and a reproducible accuracy claim. Remaining
to the 12-month ideal: hosted/multi-region ops, lineage, BI-tool interop
(LookML/dbt import), signed audit receipts, marketplace registry of packs.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 1 | ISSUES OPEN | 11 proposals, 11 accepted, 0 deferred |
| Outside Review | claude-code plan-review | Independent 2nd opinion | 0 | unavailable | no completed external review |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 0 | — | eng review required |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | skipped (no UI) | — |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | — | — |

- **OUTSIDE COVERAGE:** claude-code plan-review — unavailable (subagent launch
  rate-limited); spec-review metrics recorded with score null. No outside
  review completed; findings above are this harness only.
- **VERDICT:** CEO review complete with open items — eng review required
  before implementation ships to main.

**UNRESOLVED DECISIONS:**
- Spec reviewer never ran (rate-limited); plan is unreviewed by a second pass — eng review covers this gap.
- E2 envelope shape (`QueryReceipt` vs raw rows) is decided at strategy level; concrete field contract is an implementation-time decision owned by T2.
