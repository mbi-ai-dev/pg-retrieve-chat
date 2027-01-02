"""The chat server (docs/spec.md 2, 5 and 6): the page, and a fixed list of calls."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx2
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.types import Receive, Scope, Send

from pg_retrieve_chat.access import SignedOutError, SignIn, SignInError, TestMode
from pg_retrieve_chat.colour import theme
from pg_retrieve_chat.config import PICTURES, Config, TopicsConfig
from pg_retrieve_chat.pictures import POLICY, Pictures, shown_in
from pg_retrieve_chat.reference import reference
from pg_retrieve_chat.tracker import ACCESS, KINDS, Tracker, line

log = logging.getLogger("pg_retrieve_chat")

STATIC = Path(__file__).parent / "static"
TEST_COOKIE = "pg_retrieve_chat_test"
COOKIE = "__Host-pg-retrieve-chat"
LOGIN_COOKIE = "__Host-pg-retrieve-chat-login"
LEFT_COOKIE = "__Host-pg-retrieve-chat-left"  # on the way back from the service's sign-out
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


class AccessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    institute: str = Field("", max_length=200)
    reason: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class NewToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1, max_length=100)
    days: int = Field(ge=1, le=10_000)
    """The core has the limit that counts."""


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


def create_app(config: Config, access: TestMode | str, tracker_token: str = "") -> FastAPI:
    """Build the application. `access` is the test mode, or the client secret for sign-in."""
    if not (STATIC / "index.html").is_file():
        raise RuntimeError("the page is not built: run `npm ci && npm run build` in web/")
    security = {
        "Content-Security-Policy": policy(config),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-cache",
    }
    test = access if isinstance(access, TestMode) else None
    if (test is None) != (config.sign_in is not None):
        raise ValueError("either sign_in or the test mode")
    if config.server.public_url and config.server.public_url.startswith("https://"):
        security["Strict-Transport-Security"] = "max-age=31536000"

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            httpx2.AsyncClient(
                base_url=config.agent.url, timeout=config.agent.timeout_seconds
            ) as agent,
            httpx2.AsyncClient(
                base_url=config.core.url, timeout=config.core.timeout_seconds
            ) as core,
            httpx2.AsyncClient(timeout=20) as issuer,
            httpx2.AsyncClient(
                timeout=config.tracker.timeout_seconds if config.tracker else 10
            ) as issues,
        ):
            app.state.agent, app.state.core = agent, core
            if config.tracker:
                kind = KINDS[config.tracker.kind]
                app.state.tracker = kind(config.tracker, tracker_token, issues)
            if config.sign_in and isinstance(access, str):
                public = config.server.public_url or ""
                app.state.sign_in = SignIn(config.sign_in, public, access, issuer)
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
        if request.url.path.startswith("/chat/pictures/"):
            response.headers["Content-Security-Policy"] = POLICY
        if request.url.path.startswith("/chat/tokens"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def _refused(request: Request) -> Response | None:
        path = request.url.path
        if path in ("/health", "/ready"):
            return None
        if test:
            given = request.query_params.get("key") if path == "/" else None
            shown = request.cookies.get(TEST_COOKIE) or given or ""
            if not secrets.compare_digest(shown.encode(), test.key.encode()):
                return problem(401, "Open the address with the key that was shown at the start.")
        if request.method not in ("GET", "HEAD") and not _same_origin(request):
            return problem(403, "This call must come from the page itself.")
        return None

    def _same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if config.server.public_url:
            return origin == config.server.public_url
        return origin is not None and urlsplit(origin).netloc == request.headers.get("host")

    async def bearer(request: Request, seconds: float = 0) -> dict[str, str]:
        """The header for a call in the name of the user, good for so many seconds."""
        token = (
            test.token
            if test
            else await request.app.state.sign_in.token(request.cookies.get(COOKIE), seconds)
        )
        return {"Authorization": f"Bearer {token}"}

    @app.exception_handler(SignedOutError)
    async def signed_out(request: Request, exc: SignedOutError) -> Response:
        return problem(401, "Please sign in again.", "signed_out")

    @app.exception_handler(SignInError)
    async def not_signed_in(request: Request, exc: SignInError) -> Response:
        return plain(400, "The sign-in did not work", str(exc))

    @app.exception_handler(httpx2.HTTPError)
    async def unreachable(request: Request, exc: httpx2.HTTPError) -> Response:
        log.warning("a service did not answer: %s", type(exc).__name__)
        message = "The service does not answer. Please try again later."
        if request.url.path.startswith("/auth/") and request.method == "GET":
            return plain(502, "The sign-in did not work", message)
        return problem(502, message, "unavailable")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> Response:
        return problem(422, "The request is not valid.", "invalid")

    @app.exception_handler(HTTPException)
    async def failed(request: Request, exc: HTTPException) -> Response:
        return problem(exc.status_code, str(exc.detail))

    # the page ------------------------------------------------------------------------

    @app.get("/health")
    @app.get("/ready")  # needs no other service, so that the page can say what is missing
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def page(request: Request) -> Response:
        if test and "key" in request.query_params:  # out of the address bar and the history
            response: Response = RedirectResponse("/", 303)
            response.set_cookie(TEST_COOKIE, test.key, httponly=True, samesite="strict")
            return response
        if not test:
            try:
                request.app.state.sign_in.session(request.cookies.get(COOKIE))
            except SignedOutError:
                return RedirectResponse("/auth/login", 303)
        return FileResponse(STATIC / "index.html")

    if not test:
        _add_sign_in(app, config.sign_in.name if config.sign_in else "")

    def picture(path: Path) -> Response:
        return FileResponse(path, media_type=PICTURES[path.suffix.lower()])

    @app.get("/static/brand/logo")
    async def logo() -> Response:
        if not config.page.logo:
            raise HTTPException(404, "There is no logo.")
        return picture(config.page.logo)

    @app.get("/static/brand/icon")
    async def icon() -> Response:
        return picture(config.page.icon or STATIC / "icon.svg")

    colours = theme(config.page.color)

    @app.get("/static/brand/theme.css")
    async def theme_css() -> Response:
        return Response(colours, media_type="text/css")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    # calls ---------------------------------------------------------------------------

    pictures = Pictures(config.documents.pictures) if config.documents.pictures else None

    @app.get("/chat/session")
    async def session(request: Request) -> Response:
        headers = await bearer(request)
        answer, readable = await asyncio.gather(
            request.app.state.agent.get("/v1/models", headers=headers),
            request.app.state.core.get("/v1/collections", headers=headers),
        )
        for found in (answer, readable):
            if found.status_code != 200:
                return relay(found)
        name = "" if test else request.app.state.sign_in.session(request.cookies.get(COOKIE)).name
        can_read = bool(readable.json()["collections"])
        return JSONResponse(
            {
                "test_mode": test is not None,
                "name": name,
                "can_read": can_read,
                "access": None if can_read else await access_window(request, headers),
                "agents": [m["id"] for m in answer.json()["data"]],
                "page": config.page.model_dump(exclude={"logo", "icon"})
                | {"logo": config.page.logo is not None},
                "pdf_sites": config.pdf_sites,
                "library_access": [a.model_dump() for a in config.library_access],
                "open_rights": config.open_rights,
                "filters": [f.model_dump() for f in config.documents.filters],
                "topics": config.topics.field if config.topics else None,
                "pictures": pictures is not None,
            }
        )

    async def access_window(request: Request, headers: dict[str, str]) -> dict[str, Any] | None:
        """What a user without access sees, where requests are configured."""
        if not config.access_requests:
            return None
        me = (await request.app.state.core.get("/v1/me", headers=headers)).raise_for_status().json()
        try:
            since = await request.app.state.tracker.open_since(ACCESS, access_title(me))
        except httpx2.HTTPError:  # the window is of use without it
            since = None
        return {
            "name": me["display_name"] or me["subject"],
            "email": me["email"],
            "intro": config.access_requests.intro,
            "notice": config.access_requests.notice,
            "since": since,
        }

    async def may_read(request: Request, headers: dict[str, str]) -> bool:
        found = await request.app.state.core.get("/v1/collections", headers=headers)
        return bool(found.raise_for_status().json()["collections"])

    if config.access_requests:
        wanted = config.access_requests

        @app.post("/chat/access-request")
        async def request_access(request: Request, body: AccessRequest) -> Response:
            headers = await bearer(request)
            if await may_read(request, headers):
                return problem(409, "You have access already. Please load the page again.")
            me = (
                (await request.app.state.core.get("/v1/me", headers=headers))
                .raise_for_status()
                .json()
            )
            tracker: Tracker = request.app.state.tracker
            given = tracker.quoted(access_given(me, body))
            text = access_text(given, config.server.public_url or "", wanted.instructions)
            since = await tracker.create_once(ACCESS, access_title(me), text)
            return JSONResponse({"since": since}, 201)

    @app.get("/chat/conversations")
    async def conversations(
        request: Request, after: Annotated[str | None, Query(pattern=ID)] = None
    ) -> Response:
        params = {"limit": "50"} | ({"after": after} if after else {})
        return relay(
            await request.app.state.agent.get(
                "/v1/conversations", params=params, headers=await bearer(request)
            )
        )

    @app.get("/chat/conversations/{conversation}/items")
    async def items(
        request: Request, conversation: str, after: Annotated[str | None, Query(pattern=ID)] = None
    ) -> Response:
        params = {"limit": "100", "order": "asc"} | ({"after": after} if after else {})
        path = f"/v1/conversations/{checked(conversation)}/items"
        return relay(
            await request.app.state.agent.get(path, params=params, headers=await bearer(request))
        )

    @app.post("/chat/conversations/{conversation}")
    async def rename(request: Request, conversation: str, body: Rename) -> Response:
        path = f"/v1/conversations/{checked(conversation)}"
        change = {"metadata": {"title": body.title}}
        return relay(
            await request.app.state.agent.post(path, json=change, headers=await bearer(request))
        )

    @app.delete("/chat/conversations/{conversation}")
    async def delete(request: Request, conversation: str) -> Response:
        path = f"/v1/conversations/{checked(conversation)}"
        headers = await bearer(request)
        return relay(await request.app.state.agent.delete(path, headers=headers))

    @app.post("/chat/responses")
    async def ask(request: Request, body: Ask) -> Response:
        agent: httpx2.AsyncClient = request.app.state.agent
        headers = await bearer(request, config.turn_seconds)
        if config.access_requests and not await may_read(request, headers):
            return problem(403, "You do not have access yet.", "no_access")
        asked = agent.build_request(
            "POST",
            "/v1/responses",
            json={**body.model_dump(exclude_none=True), "stream": True, "store": True},
            headers=headers,
            timeout=httpx2.Timeout(config.agent.timeout_seconds, read=STREAM_SILENCE_S),
        )
        answer = await agent.send(asked, stream=True)
        if answer.status_code != 200:
            await answer.aread()
            await answer.aclose()
            return relay(answer)
        return Events(answer)

    @app.get("/chat/collections")
    async def collections(request: Request) -> Response:
        found = await request.app.state.core.get(
            "/v1/collections", params={"detail": "true"}, headers=await bearer(request)
        )
        if found.status_code != 200:
            return relay(found)
        return JSONResponse(
            {
                "collections": [
                    {
                        "name": c["name"],
                        "description": c.get("description") or "",
                        "documents": c["documents"],
                        "fields": {n: f["type"] for n, f in c["fields"].items()},
                    }
                    for c in found.json()["collections"]
                ]
            }
        )

    @app.get("/chat/topics")
    async def topics(request: Request) -> Response:
        await bearer(request)
        if not config.topics:
            raise HTTPException(404, "There are no topics.")
        return JSONResponse(config.topics.tree.model_dump(exclude_defaults=True))

    @app.get("/chat/documents")
    async def documents(request: Request) -> Response:
        fields = [f.field for f in config.documents.filters]
        body, folder = listing(request.query_params.multi_items(), fields, config.topics)
        headers = await bearer(request)
        core: httpx2.AsyncClient = request.app.state.core
        if folder:
            readable = await core.get("/v1/collections", headers=headers)
            if readable.status_code != 200:
                return relay(readable)
            names = [c["name"] for c in readable.json()["collections"]]
            body["collections"] = [n for n in names if f"{n}/".startswith(f"{folder}/")]
            if not body["collections"]:
                raise HTTPException(404, "There is no such folder.")
        return relay(await core.post("/v1/documents:list", json=body, headers=headers))

    @app.get("/chat/documents/{collection:path}/{doc_id}")
    async def document(
        request: Request,
        collection: str,
        doc_id: str,
        page: Annotated[int | None, Query(ge=1)] = None,
    ) -> Response:
        if not COLLECTION.fullmatch(collection) or not DOC_ID.fullmatch(doc_id):
            raise HTTPException(404, "There is no such document.")
        path = f"/v1/collections/{collection}/documents/{doc_id}"
        if page is None:
            headers, core = await bearer(request), request.app.state.core
            found, outline = await asyncio.gather(
                core.get(path, headers=headers), core.get(f"{path}/outline", headers=headers)
            )
            if found.status_code != 200:
                return relay(found)
            contents = sections(outline.json()) if outline.status_code == 200 else []
            return JSONResponse(
                about(found.json(), config.documents.links) | {"sections": contents}
            )
        return relay(
            await request.app.state.core.get(
                path, params={"pages": str(page)}, headers=await bearer(request)
            )
        )

    @app.get("/chat/pictures/{collection:path}/{doc_id}")
    async def picture_of(
        request: Request,
        collection: str,
        doc_id: str,
        link: Annotated[str, Query(max_length=1000)],
        page: Annotated[int | None, Query(ge=1)] = None,
    ) -> Response:
        missing = HTTPException(404, "There is no such picture.")
        if not COLLECTION.fullmatch(collection) or not DOC_ID.fullmatch(doc_id):
            raise missing
        headers = await bearer(request)
        if not pictures:
            raise missing
        found = await request.app.state.core.get(
            f"/v1/collections/{collection}/documents/{doc_id}",
            params={"pages": str(page)} if page else {},
            headers=headers,
        )
        if found.status_code != 200:
            return relay(found)
        if not shown_in(found.json().get("text") or "", link):
            raise missing
        picture = await pictures.read(link)
        if picture is None:
            raise missing
        return Response(picture[0], media_type=picture[1])

    if not test:  # there everybody shares one token
        _add_tokens(app, bearer)

    return app


def _add_tokens(app: FastAPI, bearer: Callable[[Request], Awaitable[dict[str, str]]]) -> None:
    """Personal tokens for other clients (docs/spec.md 7). The core keeps them."""

    @app.get("/chat/tokens")
    async def tokens(request: Request) -> Response:
        found = await request.app.state.core.get("/v1/me/tokens", headers=await bearer(request))
        if found.status_code != 200:
            return relay(found)
        now = datetime.now(UTC)
        return JSONResponse(
            {
                "tokens": [
                    {k: t[k] for k in ("id", "label", "created_at", "expires_at", "last_used_at")}
                    | {"read_only": t["role_ceiling"] == "read"}
                    for t in found.json()["tokens"]
                    if not t["revoked_at"] and datetime.fromisoformat(t["expires_at"]) > now
                ]
            }
        )

    @app.post("/chat/tokens")
    async def create(request: Request, body: NewToken) -> Response:
        wanted = {"label": body.label, "expires_in_days": body.days, "role_ceiling": "read"}
        made = await request.app.state.core.post(
            "/v1/me/tokens", json=wanted, headers=await bearer(request)
        )
        if made.status_code != 201:
            return relay(made)
        return JSONResponse(
            {k: made.json()[k] for k in ("id", "label", "expires_at", "token")}, 201
        )

    @app.delete("/chat/tokens/{token}")
    async def revoke(request: Request, token: int) -> Response:
        path = f"/v1/me/tokens/{token}"
        gone = await request.app.state.core.delete(path, headers=await bearer(request))
        return Response(status_code=204) if gone.status_code == 204 else relay(gone)


def _add_sign_in(app: FastAPI, name: str) -> None:
    def cookie(response: Response, name: str, value: str, seconds: int | None = None) -> None:
        response.set_cookie(
            name, value, max_age=seconds, secure=True, httponly=True, samesite="lax", path="/"
        )

    @app.get("/auth/login")
    async def login(request: Request) -> Response:
        address, state = await request.app.state.sign_in.begin()
        response = RedirectResponse(address, 303)
        cookie(response, LOGIN_COOKIE, state, 600)
        return response

    @app.get("/auth/callback")
    async def callback(
        request: Request, state: str = "", code: str = "", error: str = ""
    ) -> Response:
        # the cookie ties the answer to the browser that asked, against foreign sign-ins
        mine = request.cookies.get(LOGIN_COOKIE, "")
        if not state or not secrets.compare_digest(mine.encode(), state.encode()):
            raise SignInError("This sign-in is no longer known. Please start again.")
        if error or not code:
            log.warning("sign-in refused: %s", re.sub(r"[^a-z_]", "", error)[:50])
            raise SignInError("The sign-in service refused the sign-in.")
        session = await request.app.state.sign_in.finish(state, code)
        response = RedirectResponse("/", 303)
        response.delete_cookie(LOGIN_COOKIE, secure=True, httponly=True, samesite="lax")
        cookie(response, COOKIE, session)
        return response

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        await request.app.state.sign_in.end(request.cookies.get(COOKIE))
        response = JSONResponse({"address": "/auth/signed-out"})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    @app.get("/auth/signed-out")
    async def bye(request: Request) -> Response:
        """Not back to the sign-in, which would let the user in again without a question."""
        title, kept = "You are signed out", "Your conversations are kept."
        if LEFT_COOKIE in request.cookies:  # back from there
            response = plain(200, title, f"Also at {name}. {kept}", "Sign in again")
            response.delete_cookie(LEFT_COOKIE, secure=True, httponly=True, samesite="lax")
            return response
        text = (
            f"{kept} You may still be signed in at {name}, as other pages use it too. "
            "On a computer that others use, sign out there as well."
        )
        return plain(200, title, text, "Sign in again", ("/auth/leave", f"Also sign out of {name}"))

    @app.get("/auth/leave")
    async def leave(request: Request) -> Response:
        address = await request.app.state.sign_in.leave()
        if address is None:
            raise SignInError(f"Signing out of {name} is not possible from here.")
        response = RedirectResponse(address, 303)
        cookie(response, LEFT_COOKIE, "1", 300)
        return response


def plain(
    status: int,
    title: str,
    text: str,
    again: str = "Try again",
    also: tuple[str, str] | None = None,
) -> Response:
    """A small page outside the chat; `also` is a second link, with its address and its text."""
    second = f' <a href="{html.escape(also[0])}">{html.escape(also[1])}</a>' if also else ""
    return HTMLResponse(
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/style.css">'
        '<link rel="stylesheet" href="/static/brand/theme.css">'
        f'<body class="plain"><main><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>'
        f'<p><a class="go" href="/auth/login">{html.escape(again)}</a>{second}</p>'
        "</main></body></html>",
        status,
    )


def access_title(me: dict[str, Any]) -> str:
    """One per person, so that the title finds the request again."""
    return f"Access request: {line(me['subject'])}"[:255]


def access_given(me: dict[str, Any], body: AccessRequest) -> str:
    """Who asks, and what they typed."""
    lines = [
        f"Name:      {line(me['display_name']) or '-'}",
        f"Email:     {line(me['email']) or '-'}",
        f"Account:   {line(me['subject'])}",
        f"Institute: {line(body.institute) or '-'}",
        "",
        body.reason.strip(),
    ]
    return "\n".join(lines)


def access_text(given: str, site: str, instructions: str) -> str:
    """The issue for those who decide; `given` is quoted already."""
    return "\n\n".join(
        part
        for part in (
            f"Somebody who signed in at {site} asks for access.",
            given,
            "Name, email and account come from the sign-in. The rest was typed by the user.",
            instructions.strip(),
            "Close this issue when it is decided. Only then can the same person ask again.",
        )
        if part
    )


def checked(conversation: str) -> str:
    if not re.fullmatch(ID, conversation):
        raise HTTPException(404, "There is no such conversation.")
    return conversation


def listing(
    given: list[tuple[str, str]], fields: list[str], topics: TopicsConfig | None = None
) -> tuple[dict[str, Any], str]:
    """The core's request for a list of documents, from the page's; and the folder."""
    values = dict(given)
    filters: dict[str, Any] = {}
    body: dict[str, Any] = {"limit": 50, "filters": filters, "sort": "title"}
    if len(values) < len(given) or any(not v or len(v) > 1000 for v in values.values()):
        raise HTTPException(422, "Each part of the request once, and none empty.")
    folder = values.pop("folder", "")
    if folder and not COLLECTION.fullmatch(folder):
        raise HTTPException(404, "There is no such folder.")
    if topics and "topic" in values:
        if topics.field in values:
            raise HTTPException(422, "A topic, or a filter by its field, but not both.")
        filters[topics.field] = topics.tree.below(values.pop("topic"))
        if not filters[topics.field]:
            raise HTTPException(404, "There is no such topic.")
    if "cursor" in values:
        body["cursor"] = values.pop("cursor")
    if "sort" in values:
        body["sort"] = values.pop("sort")
        if body["sort"].removeprefix("-") not in ("title", *fields):
            raise HTTPException(422, "The list cannot be sorted by this.")
    for name, value in values.items():
        field, _, end = name.partition(".")
        if name in ("title", *fields):
            filters[name] = value
        elif field in fields and end in ("from", "to") and isinstance(filters.get(field, {}), dict):
            number = re.fullmatch(r"-?[0-9]{1,9}", value)  # else a date
            filters.setdefault(field, {})[end] = int(value) if number else value
        else:
            raise HTTPException(422, "The list cannot be filtered by this.")
    return body, folder


def about(document: dict[str, Any], links: list[str]) -> dict[str, Any]:
    """What the source panel needs to know of a document besides a page."""
    paged = bool(document.get("pages"))
    abstract = (document.get("metadata") or {}).get("abstract")
    return {
        **{k: document.get(k) for k in ("collection", "doc_id", "title", "version", "rights")},
        "url": web_address(links, document.get("source")),
        "total_pages": document.get("n_pages") if paged else None,
        "paged": paged,
        "reference": reference(document),
        "text": None if paged else document.get("text"),
        "abstract": abstract if isinstance(abstract, str) and abstract.strip() else None,
    }


def sections(outline: dict[str, Any]) -> list[dict[str, Any]]:
    """The headings of a document in one list, without its title, each with its place."""
    found: list[dict[str, Any]] = []

    def add(nodes: Any, depth: int) -> None:
        for node in nodes if isinstance(nodes, list) else []:
            pages = node.get("pages")
            found.append(
                {
                    "title": str(node["title"]),
                    "depth": depth,
                    "line": node["lines"][0],
                    "page": pages[0] if pages else None,
                }
            )
            add(node.get("children"), depth + 1)

    roots = outline.get("sections") or []
    add(roots, 0)
    if len(roots) == 1 and len(found) > 1:  # the title of the document
        found = [{**s, "depth": s["depth"] - 1} for s in found[1:]]
    return found


def web_address(links: list[str], source: Any) -> str | None:
    """The first template whose fields `source` has, if it gives a web address."""
    if not isinstance(source, dict):
        return None
    values = {k: str(v) for k, v in source.items() if isinstance(v, str | int) and str(v)}
    for template in links:
        if all(name in values for name in re.findall(r"\{(\w+)\}", template)):
            address = re.sub(r"\{(\w+)\}", lambda m: values[m[1]], template)
            if address.startswith(("https://", "http://")):
                return address
    return None


class Events(StreamingResponse):
    """The agent's stream as it arrives. Closing it when the reader left ends the turn."""

    def __init__(self, answer: httpx2.Response) -> None:
        # A browser keeps a stopped connection for five seconds, in the hope to use it again.
        headers = {"X-Accel-Buffering": "no", "Connection": "close"}
        super().__init__(events(answer), media_type="text/event-stream", headers=headers)
        self.answer = answer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:  # not in `events`, which may never start if the reader left at once
            await self.answer.aclose()


async def events(answer: httpx2.Response) -> AsyncIterator[bytes]:
    try:
        async for piece in answer.aiter_raw():
            yield piece
    except httpx2.HTTPError as exc:
        log.warning("a stream broke off: %s", type(exc).__name__)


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
