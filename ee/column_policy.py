"""AST-rewritten column-level security (E7).

Applies declared column policies for a caller role: ``hide`` drops the column
from the projection list; ``mask`` replaces it with a literal. The rewrite
runs on the AST and is re-verified through the same read-only gate as core
output.
"""

from __future__ import annotations

from typing import cast

import sqlglot
from sqlglot import exp

from metricgate.schema import SemanticLayer


def apply_column_policies(
    sql: str,
    layer: SemanticLayer,
    role: str,
    dialect: str = "duckdb",
) -> str:
    """Enforce every column policy matching ``role`` on a verified SELECT."""
    ast = sqlglot.parse_one(sql, dialect=dialect)
    if not isinstance(ast, exp.Select):
        raise TypeError("apply_column_policies expects a SELECT statement")

    policies = {
        (model.table, p.column): p
        for model in layer.models
        for p in model.policies
        if p.role == role
    }
    if not policies:
        return sql

    dropped_aliases: set[str] = set()
    kept: list[exp.Expression] = []
    for projection in ast.expressions:
        columns = list(projection.find_all(exp.Column))
        # Only policy-check simple column projections; aggregates/expressions
        # pass through untouched.
        if len(columns) != 1 or any(
            isinstance(node, exp.AggFunc) for node in projection.walk()
        ):
            kept.append(projection)
            continue
        col = columns[0]
        policy = policies.get((col.table or "", col.name))
        if policy is None:
            kept.append(projection)
            continue
        alias = projection.alias_or_name or col.name
        if policy.action == "hide":
            dropped_aliases.add(alias)
            continue
        kept.append(
            cast(exp.Expression, exp.alias_(exp.Literal.string(policy.mask), alias))
        )

    if not kept:
        raise ValueError(
            "column policies hid every projection for role "
            f"{role!r} — refusing to emit an empty result set"
        )
    ast.set("expressions", kept)

    order = ast.args.get("order")
    if order is not None:
        surviving = [
            o
            for o in order.expressions
            if not any(
                c.name in dropped_aliases for c in o.find_all(exp.Column)
            )
        ]
        if surviving:
            order.set("expressions", surviving)
        else:
            ast.set("order", None)

    result = ast.sql(dialect=dialect)
    # The rewrite must survive the same read-only gate as core output.
    from metricgate.verify import verify_read_only

    return verify_read_only(result, layer.catalog(), dialect)
