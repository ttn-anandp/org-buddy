from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import AuthenticationError, resolve_api_key
from app.services import Services, build_services


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


def create_app(services: Services | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime = services or build_services()
        await runtime.index.ensure_index()
        app.state.services = runtime
        yield

    app = FastAPI(
        title="Secure Knowledge Assistant",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        runtime: Services | None = getattr(request.app.state, "services", None)
        if runtime is None:
            raise HTTPException(status_code=503, detail="Service is starting")
        return {"status": "ok"}

    @app.post("/ask")
    async def ask(
        body: AskRequest,
        request: Request,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
        authorization: str | None = Header(default=None),
    ) -> dict[str, object]:
        runtime: Services = request.app.state.services
        raw_key = x_api_key
        if raw_key is None and authorization and authorization.lower().startswith("bearer "):
            raw_key = authorization[7:].strip()

        try:
            principal = resolve_api_key(raw_key, runtime.settings)
        except AuthenticationError:
            runtime.audit.record(
                team="unknown",
                tool="POST /ask",
                query=body.question,
                outcome="unauthorized",
                status_code=401,
            )
            raise HTTPException(status_code=401, detail="Invalid or missing API key") from None

        try:
            result = await runtime.agent.ask(body.question, principal.team)
        except (httpx.HTTPError, OSError, RuntimeError, TypeError, sqlite3.Error) as error:
            runtime.audit.record(
                team=principal.team,
                tool="POST /ask",
                query=body.question,
                outcome="error",
                key_id=principal.key_id,
                status_code=503,
            )
            raise HTTPException(status_code=503, detail="Knowledge service unavailable") from error

        runtime.audit.record(
            team=principal.team,
            tool="POST /ask",
            query=body.question,
            outcome="answered" if result["retrieved"] else "not_found",
            key_id=principal.key_id,
            status_code=200,
        )
        return result

    return app


app = create_app()
