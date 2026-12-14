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
from metricgate.mcp_server import _backend_from_env, create_server
from metricgate.schema import SemanticLayer

_UNAUTHORIZED = json.dumps({"error": "unauthorized"}).encode()


class BearerAuthMiddleware:
    """Pure-ASGI middleware requiring `Authorization: Bearer <token>`."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") in ("http", "websocket"):
            headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in scope.get("headers", [])
            }
            expected = f"Bearer {self.token}"
            if not hmac.compare_digest(
                headers.get("authorization", ""), expected
            ):
                await send(
                    {
                        "type": "http.response.start",
                        "status": 401,
                        "headers": [(b"content-type", b"application/json")],
                    }
                )
                await send({"type": "http.response.body", "body": _UNAUTHORIZED})
                return
        await self.app(scope, receive, send)


def build_http_app(
    layer: SemanticLayer,
    backend: Backend,
    *,
    token: str | None = None,
    host: str = "127.0.0.1",
) -> Any:
    """Build the streamable-http ASGI app, wrapped in auth when a token is set."""
    server = create_server(layer, backend)
    app = server.streamable_http_app(host=host)
    if token:
        return BearerAuthMiddleware(app, token)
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
    token = os.environ.get("METRICGATE_TOKEN")
    if not token:
        raise SystemExit(
            "METRICGATE_TOKEN is required — refusing to serve an unauthenticated endpoint"
        )
    host = os.environ.get("METRICGATE_HOST", "127.0.0.1")
    port = int(os.environ.get("METRICGATE_PORT", "8000"))
    layer = SemanticLayer.from_yaml(schema_path)
    app = build_http_app(layer, _backend_from_env(), token=token, host=host)

    import uvicorn

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
