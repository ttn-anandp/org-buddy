from __future__ import annotations

import json
import os
from typing import Any

from mcp.server.fastmcp import Context, FastMCP
from mcp.shared.exceptions import McpError
from mcp.types import ErrorData
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth import AuthenticationError, resolve_api_key
from app.services import Services, build_services
from app.tool_services import get_visible_section

services: Services = build_services()
mcp = FastMCP("Secure Knowledge Assistant")


def _request_headers(ctx: Context) -> dict[str, str]:
    request_context = getattr(ctx, "request_context", None)
    request = getattr(request_context, "request", None)
    headers = getattr(request, "headers", None)
    if headers is None:
        return {}
    return {str(key).lower(): str(value) for key, value in headers.items()}


def _principal(ctx: Context):
    headers = _request_headers(ctx)
    raw_key = headers.get("x-api-key")
    authorization = headers.get("authorization", "")
    if raw_key is None and authorization.lower().startswith("bearer "):
        raw_key = authorization[7:].strip()
    try:
        return resolve_api_key(raw_key, services.settings)
    except AuthenticationError:
        raise McpError(ErrorData(code=-32001, message="Invalid or missing API key")) from None


def _section_error() -> McpError:
    return McpError(ErrorData(code=-32004, message="I don't know."))


@mcp.tool()
async def search_knowledge(query: str, ctx: Context) -> dict[str, Any]:
    """Search knowledge visible to the team assigned to the caller's API key."""
    principal = _principal(ctx)
    results = await services.index.search(query, principal.team, limit=8)
    if results:
        answerable, _, _ = await services.agent.assess_evidence(query, results)
        if not answerable:
            results = []
    services.audit.record(
        team=principal.team,
        tool="search_knowledge",
        query=query,
        outcome="found" if results else "not_found",
        key_id=principal.key_id,
        status_code=200,
    )
    if not results:
        return {"results": [], "message": "I don't know."}
    return {
        "results": [
            {
                "title": result.title,
                "section": result.section,
                "chapter": result.chapter,
                "doc_id": result.doc_id,
                "date": result.date,
                "version": result.version,
                "snippet": result.text[:1200],
                "citation": result.citation,
            }
            for result in results
        ]
    }


@mcp.tool()
async def get_document_section(doc_id: str, section: str, ctx: Context) -> dict[str, Any]:
    """Fetch one visible section; inaccessible and unknown sections are identical."""
    principal = _principal(ctx)
    result = get_visible_section(services.index, principal.team, doc_id, section)
    if result is None:
        services.audit.record(
            team=principal.team,
            tool="get_document_section",
            query="section lookup",
            outcome="not_found",
            key_id=principal.key_id,
            status_code=404,
        )
        raise _section_error()

    services.audit.record(
        team=principal.team,
        tool="get_document_section",
        query=f"{doc_id} / {section}",
        outcome="found",
        key_id=principal.key_id,
        status_code=200,
    )
    return {
        "title": result.title,
        "doc_id": result.doc_id,
        "section": result.section,
        "chapter": result.chapter,
        "date": result.date,
        "version": result.version,
        "content": result.text,
        "citation": result.citation,
    }


@mcp.tool()
async def list_sources(ctx: Context) -> dict[str, Any]:
    """List only current sources visible to the team assigned to the caller's key."""
    principal = _principal(ctx)
    sources = services.index.list_sources(principal.team)
    services.audit.record(
        team=principal.team,
        tool="list_sources",
        query="",
        outcome="listed",
        key_id=principal.key_id,
        status_code=200,
    )
    return {"sources": sources}


class ApiKeyMiddleware:
    """Reject unauthenticated MCP HTTP requests before MCP method dispatch."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {
            key.decode("latin1").lower(): value.decode("latin1") for key, value in scope["headers"]
        }
        raw_key = headers.get("x-api-key")
        authorization = headers.get("authorization", "")
        if raw_key is None and authorization.lower().startswith("bearer "):
            raw_key = authorization[7:].strip()
        try:
            principal = resolve_api_key(raw_key, services.settings)
        except AuthenticationError:
            body = json.dumps({"detail": "Invalid or missing API key"}).encode("utf-8")
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": body})
            services.audit.record(
                team="unknown",
                tool="MCP",
                query="",
                outcome="unauthorized",
                status_code=401,
            )
            return

        # Make the resolved identity available to the MCP handler while retaining
        # the caller's key header for SDK context extraction.
        scope.setdefault("state", {})["authenticated_team"] = principal.team
        await self.app(scope, receive, send)


app = ApiKeyMiddleware(mcp.streamable_http_app())


async def _main() -> None:
    import uvicorn

    await services.index.ensure_index()
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=int(os.getenv("MCP_PORT", "8001")),
        log_level="info",
    )
    await uvicorn.Server(config).serve()


if __name__ == "__main__":
    import asyncio

    asyncio.run(_main())
