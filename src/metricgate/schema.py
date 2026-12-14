"""Pydantic v2 schema for metrics.yaml semantic-layer definitions."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from metricgate.errors import SchemaError

Scalar = str | int | float | bool | None
FilterValue = Scalar | list[Scalar] | dict[str, Scalar | list[Scalar]]


class Measure(BaseModel):
    """Aggregation applied to a metric."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["sum", "count", "avg", "min", "max", "count_distinct"]
    column: str | None = None

    @model_validator(mode="after")
    def _column_required_unless_count_star(self) -> Measure:
        if self.type != "count" and self.column is None:
            raise ValueError(f"measure type {self.type!r} requires 'column'")
        return self


class Join(BaseModel):
    """Declared join edge from this model to another.

    ``{this_model}.{left_key} = {to}.{right_key}``
    """

    model_config = ConfigDict(extra="forbid")

    to: str
    left_key: str
    right_key: str = "id"


class ColumnPolicy(BaseModel):
    """A column-security rule for one role (enforced by ee/, E7).

    ``hide`` removes the column from query output; ``mask`` replaces it with
    the ``mask`` literal. Declared here as metadata — the OSS core compiles
    it but enforcement lives in ee/.
    """

    model_config = ConfigDict(extra="forbid")

    column: str
    role: str
    action: Literal["hide", "mask"]
    mask: str = "***"


class Model(BaseModel):
    """A queryable physical table and its governance metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str
    table: str
    columns: list[str]
    joins: list[Join] = Field(default_factory=list)
    # Column carrying tenant identity; used by ee/ RLS injection. Listing it
    # here is metadata only — enforcement lives in ee/.
    rls_column: str | None = None
    policies: list[ColumnPolicy] = Field(default_factory=list)

    @model_validator(mode="after")
    def _policy_columns_declared(self) -> Model:
        for policy in self.policies:
            if policy.column not in self.columns:
                raise ValueError(
                    f"policy column {policy.column!r} is not declared on {self.name!r}"
                )
        return self


class Metric(BaseModel):
    """A governed metric: one measure over a base model with allowlists."""

    model_config = ConfigDict(extra="forbid")

    name: str
    model: str
    measure: Measure
    description: str = ""
    dimensions: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    limit_max: int = 10_000


class MetricQuery(BaseModel):
    """A request to evaluate one metric — or several over a shared model (E8).

    ``metric`` and ``metrics`` are mutually exclusive. In multi-metric mode
    every metric must share the same base model, and each dimension/filter
    must be allowed by every queried metric (intersection governance).
    """

    model_config = ConfigDict(extra="forbid")

    metric: str = ""
    metrics: list[str] = Field(default_factory=list)
    dimensions: list[str] = Field(default_factory=list)
    filters: dict[str, FilterValue] = Field(default_factory=dict)
    limit: int | None = None

    @model_validator(mode="after")
    def _exactly_one_metric_spec(self) -> MetricQuery:
        if bool(self.metric) == bool(self.metrics):
            raise ValueError("specify exactly one of 'metric' or 'metrics'")
        return self

    def metric_names(self) -> list[str]:
        return self.metrics or [self.metric]


class TimeComparison(BaseModel):
    """Period-over-period request: two inclusive date ranges (E8)."""

    model_config = ConfigDict(extra="forbid")

    column: str
    current: tuple[str, str]
    prior: tuple[str, str]


class SemanticLayer(BaseModel):
    """Root document for metrics.yaml."""

    model_config = ConfigDict(extra="forbid")

    version: str = "1"
    models: list[Model]
    metrics: list[Metric]

    @classmethod
    def from_yaml(cls, path: str | Path) -> SemanticLayer:
        data = yaml.safe_load(Path(path).read_text())
        if not isinstance(data, dict):
            raise SchemaError(f"{path}: expected a mapping document")
        return cls.model_validate(data)

    def model_named(self, name: str) -> Model:
        for model in self.models:
            if model.name == name:
                return model
        raise SchemaError(f"unknown model {name!r}")

    def metric_named(self, name: str) -> Metric:
        for metric in self.metrics:
            if metric.name == name:
                return metric
        raise SchemaError(f"unknown metric {name!r}")

    def catalog(self) -> dict[str, set[str]]:
        """Physical table name -> declared columns, used by the SQL verifier."""
        return {m.table: set(m.columns) for m in self.models}

    def resolve_field(self, metric: Metric, field: str) -> tuple[Model, str]:
        """Resolve a field ref ('column' or 'model.column') to (model, column)."""
        field = field.strip()
        base = self.model_named(metric.model)
        if "." in field:
            model_name, column = field.split(".", 1)
            model = self.model_named(model_name)
        else:
            model, column = base, field
        if column not in model.columns:
            raise SchemaError(
                f"field {field!r}: column {column!r} not declared on model {model.name!r}"
            )
        return model, column

    def reachable(self, base: Model, targets: list[str]) -> dict[str, Join]:
        """Map target table names -> the declared Join that reaches them.

        Raises GovernanceError when a target model is not joinable from the
        metric's base model through declared joins (single-hop only in v1).
        """
        from metricgate.errors import GovernanceError

        declared = {
            self.model_named(join.to).table: join for join in base.joins
        }
        needed: dict[str, Join] = {}
        for name in targets:
            model = self.model_named(name)
            if model.table == base.table:
                continue
            if model.table not in declared:
                raise GovernanceError(
                    f"model {name!r} is not joinable from base model {base.name!r}: "
                    "no declared join"
                )
            needed[model.table] = declared[model.table]
        return needed


__all__ = [
    "FilterValue",
    "Join",
    "Measure",
    "Metric",
    "MetricQuery",
    "Model",
    "Scalar",
    "SemanticLayer",
]
