"""Advisory NL -> governed-DSL interpretation (E9).

An LLM (via the injectable ``proposer``) or a deterministic keyword fallback
maps natural language to a *proposed* MetricQuery. The proposal is validated
against the semantic layer's allowlists — anything unmappable is refused —
and only the DSL is returned, never SQL. Execution still goes through the
unchanged compile+verify path; this surface adds no trust.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypedDict

from pydantic import ValidationError

from metricgate.errors import SchemaError
from metricgate.schema import MetricQuery, SemanticLayer

Proposer = Callable[[str, dict[str, Any]], dict[str, Any] | None]
"""Signature of an injected LLM proposer: (text, catalog) -> proposed query dict."""


class Interpretation(TypedDict):
    status: str
    query: dict[str, Any] | None
    rationale: str
    advisory: str


_ADVISORY = (
    "Advisory interpretation only — no SQL was generated. Review the proposed "
    "query, then call governed_metric to execute it under full verification."
)


def _catalog(layer: SemanticLayer) -> dict[str, Any]:
    return {
        "metrics": [
            {
                "name": m.name,
                "description": m.description,
                "dimensions": list(m.dimensions),
                "filters": list(m.filters),
            }
            for m in layer.metrics
        ]
    }


def _deterministic(layer: SemanticLayer, text: str) -> dict[str, Any] | None:
    """Keyword-match fallback: metric name tokens + mentioned dimensions."""
    lowered = " ".join(text.lower().replace("_", " ").split())
    matched = None
    for metric in layer.metrics:
        tokens = set(metric.name.replace("_", " ").split())
        if metric.name.lower() in text.lower() or (
            tokens and all(t in lowered.split() for t in tokens)
        ):
            matched = metric
            break
    if matched is None:
        return None
    dims = [
        d
        for d in matched.dimensions
        if d.split(".")[-1].lower() in lowered.split()
    ]
    return {
        "metric": matched.name,
        "dimensions": dims,
        "filters": {},
        "limit": None,
    }


def interpret_metric(
    layer: SemanticLayer,
    text: str,
    *,
    proposer: Proposer | None = None,
) -> Interpretation:
    """Map free text to a validated MetricQuery proposal (never SQL).

    A ``proposer`` callable (e.g. an LLM wrapper) may supply the draft; its
    output is treated as untrusted and re-validated against the schema.
    """
    if not text.strip():
        return {
            "status": "refused",
            "query": None,
            "rationale": "empty request",
            "advisory": _ADVISORY,
        }

    proposal = (
        proposer(text, _catalog(layer))
        if proposer is not None
        else _deterministic(layer, text)
    )
    if not isinstance(proposal, dict) or not proposal.get("metric"):
        return {
            "status": "refused",
            "query": None,
            "rationale": "no declared metric could be mapped from the request",
            "advisory": _ADVISORY,
        }

    try:
        query = MetricQuery(
            metric=str(proposal["metric"]),
            metrics=list(proposal.get("metrics") or []),
            dimensions=[str(d) for d in proposal.get("dimensions") or []],
            filters=dict(proposal.get("filters") or {}),
            limit=proposal.get("limit"),
        )
    except (ValidationError, TypeError) as exc:
        return {
            "status": "refused",
            "query": None,
            "rationale": f"proposal failed schema validation: {exc}",
            "advisory": _ADVISORY,
        }

    try:
        metrics = [layer.metric_named(n) for n in query.metric_names()]
        for metric in metrics:
            bad_dims = [d for d in query.dimensions if d not in metric.dimensions]
            bad_filters = [f for f in query.filters if f not in metric.filters]
            if bad_dims or bad_filters:
                raise SchemaError(
                    f"undeclared dimensions {bad_dims} / filters {bad_filters}"
                    f" on metric {metric.name!r}"
                )
        for dim in query.dimensions:
            layer.resolve_field(metrics[0], dim)
        for field in query.filters:
            layer.resolve_field(metrics[0], field)
    except SchemaError as exc:
        return {
            "status": "refused",
            "query": None,
            "rationale": f"proposal references undeclared fields: {exc}",
            "advisory": _ADVISORY,
        }

    return {
        "status": "proposed",
        "query": query.model_dump(exclude={"metric"} if query.metrics else {"metrics"}),
        "rationale": "mapped request to a governed query within declared allowlists",
        "advisory": _ADVISORY,
    }
