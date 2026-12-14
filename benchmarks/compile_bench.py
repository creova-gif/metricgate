"""Seeded, reproducible compile+verify benchmark (synthetic tier).

Run:  .venv/bin/python benchmarks/compile_bench.py
Reports p50/p99 latency for the full metrics.yaml -> verified SQL path.
Synthetic tier only — not production evidence (per EVALUATION_METHODOLOGY).
"""

from __future__ import annotations

import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from metricgate.compiler import Compiler
from metricgate.schema import MetricQuery, SemanticLayer

ITERATIONS = 1_000
SEED_YAML = Path(__file__).resolve().parents[1] / "tests/fixtures/metrics.yaml"

QUERIES = [
    MetricQuery(metric="revenue"),
    MetricQuery(
        metric="revenue",
        dimensions=["status", "customers.segment"],
        filters={"status": "paid", "customers.segment": "enterprise"},
        limit=100,
    ),
    MetricQuery(metric="unique_buyers", filters={}),
]


def main() -> None:
    layer = SemanticLayer.from_yaml(SEED_YAML)
    compiler = Compiler(layer)
    samples: list[float] = []
    for i in range(ITERATIONS):
        query = QUERIES[i % len(QUERIES)]
        start = time.perf_counter()
        compiler.compile(query)
        samples.append((time.perf_counter() - start) * 1e6)
    samples.sort()
    p50 = statistics.median(samples)
    p99 = samples[int(len(samples) * 0.99) - 1]
    print(f"tier=synthetic iterations={ITERATIONS} p50_us={p50:.0f} p99_us={p99:.0f}")


if __name__ == "__main__":
    main()
