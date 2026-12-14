"""`metricgate` CLI — lint, describe, and dry-run governed queries (E11).

Commands:
    metricgate check <metrics.yaml>           validate schema (optionally vs live DB)
    metricgate metrics <metrics.yaml>         list declared metrics
    metricgate describe <metrics.yaml> <name> show one metric's contract
    metricgate sql <metrics.yaml> <name>      print compiled+verified SQL (no exec)
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from metricgate.compiler import Compiler
from metricgate.errors import MetricGateError
from metricgate.schema import MetricQuery, SemanticLayer
from metricgate.service import describe_metric, list_metrics


def _load(path: str) -> SemanticLayer:
    return SemanticLayer.from_yaml(path)


def _cmd_check(args: argparse.Namespace) -> int:
    layer = _load(args.schema)
    print(
        f"ok: {len(layer.models)} models, {len(layer.metrics)} metrics "
        f"(schema version {layer.version})"
    )
    for m in layer.metrics:
        print(f"  metric {m.name}: {m.measure.type} over {m.model}")
    if args.duckdb:
        import duckdb

        conn = duckdb.connect(args.duckdb, read_only=True)
        try:
            missing = []
            for model in layer.models:
                try:
                    cols = {
                        r[1]
                        for r in conn.execute(
                            f"PRAGMA table_info({model.table})"
                        ).fetchall()
                    }
                except duckdb.CatalogException:
                    missing.append(f"table {model.table!r} not found")
                    continue
                for col in model.columns:
                    if col not in cols:
                        missing.append(f"{model.table}.{col} not in database")
            if missing:
                for item in missing:
                    print(f"error: {item}", file=sys.stderr)
                return 1
            print(f"ok: live schema at {args.duckdb} covers all declared tables/columns")
        finally:
            conn.close()
    return 0


def _cmd_metrics(args: argparse.Namespace) -> int:
    print(json.dumps(list_metrics(_load(args.schema)), indent=2))
    return 0


def _cmd_describe(args: argparse.Namespace) -> int:
    print(json.dumps(describe_metric(_load(args.schema), args.metric), indent=2))
    return 0


def _cmd_sql(args: argparse.Namespace) -> int:
    layer = _load(args.schema)
    filters: dict[str, Any] = json.loads(args.filters) if args.filters else {}
    query = MetricQuery(
        metric=args.metric,
        dimensions=list(args.dim or []),
        filters=filters,
        limit=args.limit,
    )
    compiler = Compiler(layer, dialect=args.dialect)
    if args.explain:
        plan = compiler.explain(query)
        print("--- explain ---")
        print(f"metric:      {plan['metric']} (base table: {plan['base_table']})")
        for j in plan["joins"]:
            print(f"join:        {j['table']} ON {j['on']}")
        if not plan["joins"]:
            print("joins:       none needed")
        print(f"dimensions:  {plan['dimensions'] or 'none'}")
        print(f"filters:     {json.dumps(plan['filters']) or '{}'}")
        print(f"limit:       {plan['limit']}")
        print(f"verify:      {plan['verification']}")
        print("--- verified sql ---")
    print(compiler.compile(query))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metricgate",
        description="Governed semantic layer: lint schemas and dry-run verified SQL.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="validate metrics.yaml")
    p.add_argument("schema")
    p.add_argument("--duckdb", help="also verify tables/columns against this DuckDB file")
    p.set_defaults(fn=_cmd_check)

    p = sub.add_parser("metrics", help="list declared metrics")
    p.add_argument("schema")
    p.set_defaults(fn=_cmd_metrics)

    p = sub.add_parser("describe", help="show one metric's governed contract")
    p.add_argument("schema")
    p.add_argument("metric")
    p.set_defaults(fn=_cmd_describe)

    p = sub.add_parser("sql", help="print compiled + verified SQL (no execution)")
    p.add_argument("schema")
    p.add_argument("metric")
    p.add_argument("--dim", action="append", help="dimension (repeatable)")
    p.add_argument("--filters", help="filter DSL as JSON")
    p.add_argument("--limit", type=int)
    p.add_argument("--dialect", default="duckdb")
    p.add_argument("--explain", action="store_true", help="show join/verify plan first")
    p.set_defaults(fn=_cmd_sql)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return int(args.fn(args))
    except MetricGateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
