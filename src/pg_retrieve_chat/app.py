"""The chat server (docs/spec.md 2, 5 and 6): the page, and a fixed list of calls.

Only the test mode exists so far: every call is made with one core token from the
environment, and a start key in the first address keeps out others on the same machine.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx2
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from pg_retrieve_chat.config import Config

log = logging.getLogger("pg_retrieve_chat")

STATIC = Path(__file__).parent / "static"
COOKIE = "pg_retrieve_chat_test"
ID = r"^[A-Za-z0-9_-]{1,100}$"
COLLECTION = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*")
DOC_ID = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._:-]*")
STREAM_SILENCE_S = 60.0
"""The agent sends a comment every 15 seconds while it has nothing else to say."""


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(max_length=200)
    input: str = Field(min_length=1, max_length=100_000)
    conversation: str | None = Field(None, pattern=ID)


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)


def policy(config: Config) -> str:
    """The content security policy: the page's own address, and the sites of the PDFs."""
    sites = {f"{p.scheme}://{p.netloc}" for p in map(urlsplit, config.pdf_sites)}
    return "; ".join(
        [
            "default-src 'none'",
            "script-src 'self'",
            "worker-src 'self'",
            "style-src 'self'",
            "font-src 'self'",
            "img-src 'self' blob:",
            " ".join(["connect-src 'self'", *sorted(sites)]),
            "form-action 'none'",
            "base-uri 'none'",
            "frame-ancestors 'none'",
        ]
    )


def problem(status: int, message: str, code: str | None = None) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "code": code}}, status)


def create_app(config: Config, *, token: str, key: str) -> FastAPI:
    """Build the application in test mode: `token` for all calls, `key` to get in."""
    headers = {"Authorization": f"Bearer {token}"}
    security = {
        "Content-Security-Policy": policy(config),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-cache",
    }

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx2.AsyncClient(
                base_url=config.agent.url, headers=headers, timeout=config.agent.timeout_seconds
            ) as agent,
            httpx2.AsyncClient(
                base_url=config.core.url, headers=headers, timeout=config.core.timeout_seconds
            ) as core,
        ):
            app.state.agent, app.state.core = agent, core
            yield

    app = FastAPI(
        title="pg-retrieve-chat", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = _refused(request) or await call_next(request)
        for name, value in security.items():
            response.headers[name] = value
        return response

    def _refused(request: Request) -> Response | None:
        if request.url.path == "/health":
            return None
        given = request.query_params.get("key") if request.url.path == "/" else None
        if not secrets.compare_digest((request.cookies.get(COOKIE) or given or "").encode(),
                                      key.encode()):  # fmt: skip
            return problem(401, "Open the address with the key that was shown at the start.")
        if request.method not in ("GET", "HEAD") and not _same_origin(request):
            return problem(403, "This call must come from the page itself.")
        return None

    @app.exception_handler(httpx2.HTTPError)
    async def unreachable(request: Request, exc: httpx2.HTTPError) -> Response:
        log.warning("a service did not answer: %s", type(exc).__name__)
        return problem(502, "The service does not answer. Please try again later.", "unavailable")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> Response:
        return problem(422, "The request is not valid.", "invalid")

    @app.exception_handler(HTTPException)
    async def failed(request: Request, exc: HTTPException) -> Response:
        return problem(exc.status_code, str(exc.detail))

    # the page ------------------------------------------------------------------------

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def page(request: Request) -> Response:
        if "key" in request.query_params:  # out of the address bar and the history
            response: Response = RedirectResponse("/", 303)
            response.set_cookie(COOKIE, key, httponly=True, samesite="strict")
            return response
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # calls ---------------------------------------------------------------------------

    @app.get("/api/session")
    async def session(request: Request) -> Response:
        answer = await request.app.state.agent.get("/v1/models")
        if answer.status_code != 200:
            return relay(answer)
        return JSONResponse(
            {
                "test_mode": True,
                "agents": [m["id"] for m in answer.json()["data"]],
                "page": config.page.model_dump(),
                "pdf_sites": config.pdf_sites,
                "library_access": [a.model_dump() for a in config.library_access],
                "open_rights": config.open_rights,
            }
        )

    @app.get("/api/conversations")
    async def conversations(
        request: Request, after: Annotated[str | None, Query(pattern=ID)] = None
    ) -> Response:
        params = {"limit": "50"} | ({"after": after} if after else {})
        return relay(await request.app.state.agent.get("/v1/conversations", params=params))

    @app.get("/api/conversations/{conversation}/items")
    async def items(
        request: Request, conversation: str, after: Annotated[str | None, Query(pattern=ID)] = None
    ) -> Response:
        params = {"limit": "100", "order": "asc"} | ({"after": after} if after else {})
        path = f"/v1/conversations/{checked(conversation)}/items"
        return relay(await request.app.state.agent.get(path, params=params))

    @app.post("/api/conversations/{conversation}")
    async def rename(request: Request, conversation: str, body: Rename) -> Response:
        path = f"/v1/conversations/{checked(conversation)}"
        change = {"metadata": {"title": body.title}}
        return relay(await request.app.state.agent.post(path, json=change))

    @app.delete("/api/conversations/{conversation}")
    async def delete(request: Request, conversation: str) -> Response:
        path = f"/v1/conversations/{checked(conversation)}"
        return relay(await request.app.state.agent.delete(path))

    @app.post("/api/responses")
    async def ask(request: Request, body: Ask) -> Response:
        agent: httpx2.AsyncClient = request.app.state.agent
        asked = agent.build_request(
            "POST",
            "/v1/responses",
            json={**body.model_dump(exclude_none=True), "stream": True, "store": True},
            timeout=httpx2.Timeout(config.agent.timeout_seconds, read=STREAM_SILENCE_S),
        )
        answer = await agent.send(asked, stream=True)
        if answer.status_code != 200:
            await answer.aread()
            await answer.aclose()
            return relay(answer)
        return StreamingResponse(
            events(answer), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get("/api/documents/{collection:path}/{doc_id}")
    async def document(
        request: Request, collection: str, doc_id: str, page: Annotated[int, Query(ge=1)]
    ) -> Response:
        if not COLLECTION.fullmatch(collection) or not DOC_ID.fullmatch(doc_id):
            raise HTTPException(404, "There is no such document.")
        path = f"/v1/collections/{collection}/documents/{doc_id}"
        return relay(await request.app.state.core.get(path, params={"pages": str(page)}))

    return app


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc == request.headers.get("host")


def checked(conversation: str) -> str:
    if not re.fullmatch(ID, conversation):
        raise HTTPException(404, "There is no such conversation.")
    return conversation


async def events(answer: httpx2.Response) -> AsyncIterator[bytes]:
    """The agent's stream as it arrives. Closing it when the reader left ends the turn."""
    try:
        async for piece in answer.aiter_raw():
            yield piece
    except httpx2.HTTPError as exc:
        log.warning("a stream broke off: %s", type(exc).__name__)
    finally:
        await answer.aclose()


def relay(answer: httpx2.Response) -> Response:
    """An answer of agent or core, with errors in one form."""
    if answer.status_code < 400:
        kind = answer.headers.get("content-type", "application/json")
        return Response(answer.content, answer.status_code, media_type=kind)
    try:
        body: Any = answer.json()
    except json.JSONDecodeError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return problem(answer.status_code, str(error.get("message")), error.get("code"))
    message = str(body.get("message", "")) if isinstance(body, dict) else ""
    return problem(answer.status_code, message or "The service refused the call.", error)
