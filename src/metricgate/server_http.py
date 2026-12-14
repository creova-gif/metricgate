"""Remote MCP transport: streamable-http with bearer-token auth (E4).

`metricgate-serve` runs one governed endpoint for a team. Authentication is a
single bearer token (METRICGATE_TOKEN) compared in constant time; the token is
never logged. TLS termination is a deployment concern (see deploy notes).
"""

from __future__ import annotations

import hmac
import json
import os
from typing import Any

from metricgate.backends import Backend
from metricgate.identity import CallerIdentity, current_identity
from metricgate.mcp_server import _backend_from_env, create_server
from metricgate.schema import SemanticLayer

_UNAUTHORIZED = json.dumps({"error": "unauthorized"}).encode()


class BearerAuthMiddleware:
    """Pure-ASGI middleware requiring `Authorization: Bearer <token>`.

    ``claims`` maps each valid token to its verified identity (org/role);
    a token mapping to ``None`` authenticates with no identity claims.
    Authenticated claims are stamped into ``current_identity`` for the
    duration of the request (E5).
    """

    def __init__(self, app: Any, claims: dict[str, CallerIdentity | None]) -> None:
        self.app = app
        self.claims = claims

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in scope.get("headers", [])
            }
            auth = headers.get("authorization", "")
            presented = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else ""
            matched = next(
                (
                    t
                    for t in self.claims
                    if hmac.compare_digest(presented, t)
                ),
                None,
            )
            if matched is None:
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send({"type": "http.response.body", "body": _UNAUTHORIZED})
                return
            reset = current_identity.set(self.claims[matched])
            try:
                await self.app(scope, receive, send)
            finally:
                current_identity.reset(reset)
            return
        await self.app(scope, receive, send)


def _claims_from_env() -> dict[str, CallerIdentity | None]:
    """Parse METRICGATE_TOKEN / METRICGATE_TOKEN_CLAIMS into a token→identity map.

    METRICGATE_TOKEN_CLAIMS is a JSON object mapping each bearer token to
    ``{"org_id": ..., "role": ...}`` (either field optional). METRICGATE_TOKEN
    alone authenticates one token with no identity claims.
    """
    raw = os.environ.get("METRICGATE_TOKEN_CLAIMS")
    if raw:
        parsed = json.loads(raw)
        return {
            token: CallerIdentity(
                org_id=claim.get("org_id"), role=claim.get("role")
            )
            for token, claim in parsed.items()
        }
    token = os.environ.get("METRICGATE_TOKEN")
    return {token: None} if token else {}


def build_http_app(
    layer: SemanticLayer,
    backend: Backend,
    *,
    token: str | None = None,
    claims: dict[str, CallerIdentity | None] | None = None,
    host: str = "127.0.0.1",
) -> Any:
    """Build the streamable-http ASGI app, wrapped in auth when tokens are set."""
    server = create_server(layer, backend)
    app = server.streamable_http_app(host=host)
    token_claims: dict[str, CallerIdentity | None]
    if claims is not None:
        token_claims = claims
    else:
        token_claims = {token: None} if token else {}
    if token_claims:
        return BearerAuthMiddleware(app, token_claims)
    return app


def main() -> None:
    """Serve governed tools over streamable-http.

    Environment: METRICGATE_SCHEMA (required), METRICGATE_BACKEND and driver
    env (as metricgate-mcp), METRICGATE_TOKEN (required — the server refuses
    to start without one), METRICGATE_HOST / METRICGATE_PORT.
    """
    schema_path = os.environ.get("METRICGATE_SCHEMA")
    if not schema_path:
        raise SystemExit("METRICGATE_SCHEMA is required (path to metrics.yaml)")
    claims = _claims_from_env()
    if not claims:
        raise SystemExit(
            "METRICGATE_TOKEN or METRICGATE_TOKEN_CLAIMS is required — "
            "refusing to serve an unauthenticated endpoint"
        )
    host = os.environ.get("METRICGATE_HOST", "127.0.0.1")
    port = int(os.environ.get("METRICGATE_PORT", "8000"))
    layer = SemanticLayer.from_yaml(schema_path)
    app = build_http_app(layer, _backend_from_env(), claims=claims, host=host)

    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
