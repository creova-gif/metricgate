# Contributing to MetricGate

## Setup

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,duckdb,mcp]"
```

## Required checks

Every change must pass, before review:

```bash
pytest                        # full suite incl. adversarial governance cases
mypy --strict src/ ee/ tests/
ruff check src/ ee/ tests/
```

## Repo invariants

See `AGENTS.md` and `CLAUDE.md` — they are load-bearing:

- **Open-core boundary.** Core engine stays Apache-2.0 outside `ee/`.
  Enterprise governance lives only inside `ee/`, which must degrade cleanly:
  core tests must pass with `ee/` deleted.
- **No unverified claims.** Latency/cost/accuracy numbers require a seeded,
  reproducible benchmark under `benchmarks/`.
- **Moat register.** Update `docs/strategy/moat_register.yaml` when a change
  advances a capability or maturity gate (`M0–M6`). Never inflate a gate
  without reproducible evidence.
- **Architecture decisions** go in `docs/adr/`; security-relevant changes must
  keep `docs/THREAT_MODEL.md` (STRIDE) current.
- Update `TASKS.md` and `CHANGELOG.md` with user-visible changes.

## Style

Python 3.12+, Pydantic v2, `mypy --strict`. Imports at module top level;
lazy imports only where a dependency is optional (documented in place).
