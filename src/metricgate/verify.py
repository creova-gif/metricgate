"""Read-only SQL verifier: an independent AST gate over generated SQL.

Every statement MetricGate emits — and any SQL supplied for verification —
is re-parsed and walked. The check is intentionally allowlist-flavoured:
one statement, rooted at SELECT, no DDL/DML/dangerous nodes anywhere in the
tree, every table in the declared catalog, every column resolvable, and
function calls restricted to a named allowlist.
"""

from __future__ import annotations

from collections.abc import Mapping

import sqlglot
from sqlglot import exp

from metricgate.errors import UnsafeSqlError

# Nodes that must never appear anywhere in a verified query tree.
# (typed loosely: sqlglot stubs don't expose a common ancestor for all of these)
_FORBIDDEN_TYPES: tuple[type, ...] = (
    exp.DDL,          # Drop, Create, Alter, TruncateTable, Grant, ...
    exp.DML,          # Insert, Update, Delete, Merge
    exp.Union,
    exp.Intersect,
    exp.Except,
    exp.Subquery,
    exp.Command,      # PRAGMA-as-command, ATTACH, COPY, vendor escapes
    exp.Transaction,
    exp.Commit,
    exp.SetItem,
    exp.Attach,
    exp.Pragma,
    exp.Pivot,
    exp.Placeholder,
    exp.Parameter,
)

# Optional defensive additions: present in some sqlglot versions/dialects.
_EXTRA_FORBIDDEN_NAMES = (
    "Copy",
    "Detach",
    "Execute",
    "Prepare",
    "Analyze",
    "Values",
    "UDTF",
    "TableSample",
)

FORBIDDEN_TYPES: tuple[type, ...] = _FORBIDDEN_TYPES + tuple(
    t
    for t in (getattr(exp, name, None) for name in _EXTRA_FORBIDDEN_NAMES)
    if isinstance(t, type)
)

# Scalar / analytic functions a governed metric may legitimately use.
ALLOWED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "sum",
        "avg",
        "min",
        "max",
        "count",
        "abs",
        "round",
        "floor",
        "ceil",
        "greatest",
        "least",
        "coalesce",
        "nullif",
        "ifnull",
        "lower",
        "upper",
        "trim",
        "length",
        "concat",
        "substring",
        "replace",
        "date_trunc",
        "datediff",
        "date_diff",
        "extract",
        "year",
        "month",
        "day",
        "now",
        "current_date",
    }
)


def _table_key(table: exp.Table) -> str:
    parts = [table.catalog, table.db, table.name]
    return ".".join(p for p in parts if p)


def _resolve_table(node: exp.Table, catalog: Mapping[str, set[str]]) -> str:
    """Return the catalog key a table node maps to, or raise."""
    qualified = _table_key(node).lower()
    bare = node.name.lower()
    for key in (qualified, bare):
        if key in catalog:
            return key
    raise UnsafeSqlError(f"table {qualified!r} is not in the declared catalog")


def verify_read_only(
    sql: str,
    catalog: Mapping[str, set[str]],
    dialect: str = "duckdb",
) -> str:
    """Verify ``sql`` is a single read-only SELECT over ``catalog``.

    Returns the input SQL unchanged on success; raises UnsafeSqlError on any
    violation. ``catalog`` maps table name (bare or ``db.table``) to the set
    of declared column names.
    """
    lowered_catalog = {k.lower(): {c.lower() for c in v} for k, v in catalog.items()}

    try:
        statements = [s for s in sqlglot.parse(sql, dialect=dialect) if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        raise UnsafeSqlError(f"SQL failed to parse: {exc}") from exc

    if len(statements) != 1:
        raise UnsafeSqlError(
            f"expected exactly one statement, got {len(statements)}"
        )
    root = statements[0]
    if not isinstance(root, exp.Select):
        raise UnsafeSqlError(
            f"only SELECT statements are allowed, got {type(root).__name__}"
        )

    table_keys: set[str] = set()
    columns: list[exp.Column] = []
    for node in root.walk():
        if isinstance(node, FORBIDDEN_TYPES):
            raise UnsafeSqlError(
                f"forbidden expression {type(node).__name__} in query"
            )
        if isinstance(node, exp.Star):
            # '*' is only legitimate inside COUNT(*); everywhere else it
            # bypasses the column allowlist.
            parent = node.parent
            if not isinstance(parent, exp.Count):
                raise UnsafeSqlError("'*' is only allowed inside COUNT()")
        elif isinstance(node, exp.Table):
            table_keys.add(_resolve_table(node, lowered_catalog))
        elif isinstance(node, exp.Column):
            columns.append(node)
        elif isinstance(node, exp.Anonymous):
            raise UnsafeSqlError(
                f"unrecognized function {node.sql_name()!r} is not allowed"
            )
        elif (
            # And/Or/Xor subclass Func but are operators, not calls.
            not isinstance(node, exp.Connector)
            and isinstance(node, exp.Func)
            and node.sql_name().lower() not in ALLOWED_FUNCTIONS
        ):
            raise UnsafeSqlError(
                f"function {node.sql_name()!r} is not in the allowlist"
            )

    unqualified_columns = {
        c.lower() for key in table_keys for c in lowered_catalog[key]
    }
    for column in columns:
        if column.table:
            key = _resolve_table(
                exp.to_table(column.table), lowered_catalog
            )
            if column.name.lower() not in lowered_catalog[key]:
                raise UnsafeSqlError(
                    f"column {column.sql()!r} is not declared on table {key!r}"
                )
        elif column.name.lower() not in unqualified_columns:
            raise UnsafeSqlError(
                f"column {column.name!r} is not declared on any queried table"
            )
    return sql
