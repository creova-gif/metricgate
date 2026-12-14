"""AST-injected row-level security.

Rewrites a verified query so every rls-declared table it touches carries a
tenant predicate — done on the AST, not the SQL text, so injection cannot be
bypassed by quoting tricks.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from metricgate.schema import SemanticLayer


def apply_rls(
    sql: str,
    layer: SemanticLayer,
    org_id: str,
    dialect: str = "duckdb",
) -> str:
    """Add ``{table}.{rls_column} = <org_id>`` predicates for every
    rls-declared table referenced in ``sql``. Returns re-verified SQL."""
    ast = sqlglot.parse_one(sql, dialect=dialect)
    if not isinstance(ast, exp.Select):
        raise TypeError("apply_rls expects a SELECT statement")

    rls_by_table = {
        model.table: model.rls_column for model in layer.models if model.rls_column
    }
    touched = {node.name for node in ast.find_all(exp.Table)}

    for table, column in sorted(rls_by_table.items()):
        if table not in touched:
            continue
        predicate = exp.EQ(
            this=exp.column(column, table=table),
            expression=exp.convert(org_id),
        )
        ast = ast.where(predicate, copy=False)

    result = ast.sql(dialect=dialect)
    # The rewrite must survive the same read-only gate as core output.
    from metricgate.verify import verify_read_only

    return verify_read_only(result, layer.catalog(), dialect)
