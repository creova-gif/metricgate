"""metrics.yaml -> sqlglot AST -> verified SQL.

Queries are constructed as ASTs — never string interpolation — then
re-verified by verify_read_only before being returned.
"""

from __future__ import annotations

from typing import Any, cast

from sqlglot import exp

from metricgate.errors import GovernanceError, SchemaError
from metricgate.schema import FilterValue, Metric, MetricQuery, Model, SemanticLayer
from metricgate.verify import verify_read_only


def _column(model: Model, name: str) -> exp.Column:
    return exp.column(name, table=model.table)


def _measure_expr(metric: Metric, base: Model) -> exp.Expression:
    """Build the aggregation expression for a metric's measure."""
    measure = metric.measure
    column = _column(base, measure.column) if measure.column else exp.Star()
    if measure.type == "sum":
        return exp.Sum(this=column)
    if measure.type == "count":
        return exp.Count(this=column)
    if measure.type == "avg":
        return exp.Avg(this=column)
    if measure.type == "min":
        return exp.Min(this=column)
    if measure.type == "max":
        return exp.Max(this=column)
    return exp.Count(this=exp.Distinct(expressions=[column]))


_OP_MAP = {
    "$eq": exp.EQ,
    "$ne": exp.NEQ,
    "$gt": exp.GT,
    "$gte": exp.GTE,
    "$lt": exp.LT,
    "$lte": exp.LTE,
}


def _predicate(column: exp.Expression, value: FilterValue) -> exp.Expression:
    """Turn a filter value into a predicate expression.

    Scalars -> equality. Lists -> IN. Dicts -> operator form:
    ``{"$gte": 10}``, ``{"$in": [...]}``, ``{"$between": [a, b]}``,
    ``{"$like": "x%"}``, ``{"$null": true}``.
    """
    if isinstance(value, dict):
        if not value:
            raise GovernanceError("empty filter object")
        predicates: list[exp.Expression] = []
        for op, operand in value.items():
            if op in _OP_MAP:
                predicates.append(
                    cast(
                        exp.Expression,
                        _OP_MAP[op](
                            this=column.copy(), expression=exp.convert(operand)
                        ),
                    )
                )
            elif op == "$in":
                if not isinstance(operand, list) or not operand:
                    raise GovernanceError("$in requires a non-empty list")
                in_expr: exp.Expression = exp.In(
                    this=column.copy(),
                    expressions=[exp.convert(v) for v in operand],
                )
                predicates.append(in_expr)
            elif op == "$between":
                if not isinstance(operand, list) or len(operand) != 2:
                    raise GovernanceError("$between requires [low, high]")
                predicates.append(
                    exp.Between(
                        this=column.copy(),
                        low=exp.convert(operand[0]),
                        high=exp.convert(operand[1]),
                    )
                )
            elif op == "$like":
                predicates.append(
                    exp.Like(this=column.copy(), expression=exp.convert(operand))
                )
            elif op == "$null":
                predicates.append(
                    exp.Is(this=column.copy(), expression=exp.Null())
                    if operand
                    else exp.Not(this=exp.Is(this=column.copy(), expression=exp.Null()))
                )
            else:
                raise GovernanceError(f"unsupported filter operator {op!r}")
        combined = predicates[0]
        for pred in predicates[1:]:
            combined = exp.And(this=combined, expression=pred)
        return combined
    if isinstance(value, list):
        if not value:
            raise GovernanceError("empty filter list")
        return exp.In(this=column, expressions=[exp.convert(v) for v in value])
    if value is None:
        return exp.Is(this=column, expression=exp.Null())
    return exp.EQ(this=column, expression=exp.convert(value))


class Compiler:
    """Compiles governed metric queries into verified read-only SQL."""

    def __init__(self, layer: SemanticLayer, dialect: str = "duckdb") -> None:
        self.layer = layer
        self.dialect = dialect

    def compile(self, query: MetricQuery) -> str:
        metric = self.layer.metric_named(query.metric)
        base = self.layer.model_named(metric.model)

        unknown_dims = [d for d in query.dimensions if d not in metric.dimensions]
        if unknown_dims:
            raise GovernanceError(
                f"dimensions {unknown_dims} not allowed on metric {metric.name!r}"
            )
        unknown_filters = [f for f in query.filters if f not in metric.filters]
        if unknown_filters:
            raise GovernanceError(
                f"filters {unknown_filters} not allowed on metric {metric.name!r}"
            )

        # Resolve every referenced field to (model, column); collect which
        # models are actually needed so joins stay minimal and declared.
        needed_models = {base.name}
        dim_cols: list[exp.Column] = []
        for dim in query.dimensions:
            model, column = self.layer.resolve_field(metric, dim)
            needed_models.add(model.name)
            dim_cols.append(_column(model, column))
        filter_fields: list[tuple[Model, str, FilterValue]] = []
        for field, value in query.filters.items():
            model, column = self.layer.resolve_field(metric, field)
            needed_models.add(model.name)
            filter_fields.append((model, column, value))

        joins = self.layer.reachable(base, sorted(needed_models - {base.name}))

        select = exp.select(
            exp.alias_(_measure_expr(metric, base), metric.name), *dim_cols
        ).from_(base.table)
        for table_name, join in joins.items():
            target = self.layer.model_named(join.to)
            condition = exp.EQ(
                this=_column(base, join.left_key),
                expression=_column(target, join.right_key),
            )
            select = select.join(table_name, on=condition)
        for model, column, value in filter_fields:
            select = select.where(_predicate(_column(model, column), value))

        if dim_cols:
            select = select.group_by(*dim_cols)
        limit = metric.limit_max if query.limit is None else min(query.limit, metric.limit_max)
        if limit <= 0:
            raise GovernanceError("limit must be positive")
        select = select.limit(limit)

        sql = select.sql(dialect=self.dialect)
        return verify_read_only(sql, self.layer.catalog(), self.dialect)

    def explain(self, query: MetricQuery) -> dict[str, Any]:
        """Describe what compile() will emit: joins, predicates, limit (E11).

        Replays the same resolution steps without generating SQL. Raises the
        same GovernanceError/SchemaError for disallowed requests.
        """
        metric = self.layer.metric_named(query.metric)
        base = self.layer.model_named(metric.model)
        unknown_dims = [d for d in query.dimensions if d not in metric.dimensions]
        if unknown_dims:
            raise GovernanceError(
                f"dimensions {unknown_dims} not allowed on metric {metric.name!r}"
            )
        unknown_filters = [f for f in query.filters if f not in metric.filters]
        if unknown_filters:
            raise GovernanceError(
                f"filters {unknown_filters} not allowed on metric {metric.name!r}"
            )
        needed_models = {base.name}
        for dim in query.dimensions:
            model, _ = self.layer.resolve_field(metric, dim)
            needed_models.add(model.name)
        for field in query.filters:
            model, _ = self.layer.resolve_field(metric, field)
            needed_models.add(model.name)
        joins = self.layer.reachable(base, sorted(needed_models - {base.name}))
        limit = (
            metric.limit_max
            if query.limit is None
            else min(query.limit, metric.limit_max)
        )
        return {
            "metric": metric.name,
            "base_table": base.table,
            "joins": [
                {
                    "table": self.layer.model_named(j.to).table,
                    "on": f"{base.table}.{j.left_key} = "
                    f"{self.layer.model_named(j.to).table}.{j.right_key}",
                }
                for j in joins.values()
            ],
            "dimensions": list(query.dimensions),
            "filters": {k: v for k, v in query.filters.items()},
            "limit": limit,
            "verification": "read-only AST check: SELECT only, no "
            "DDL/DML/union/subquery, allowlisted tables/columns/functions",
        }


def compile_metric(
    layer: SemanticLayer,
    metric: str,
    *,
    dimensions: list[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int | None = None,
    dialect: str = "duckdb",
) -> str:
    """Convenience wrapper: build a MetricQuery and compile it."""
    try:
        query = MetricQuery(
            metric=metric,
            dimensions=dimensions or [],
            filters=filters or {},
            limit=limit,
        )
    except Exception as exc:
        raise SchemaError(str(exc)) from exc
    return Compiler(layer, dialect).compile(query)
