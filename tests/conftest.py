"""A stand-in for agent and core on one port, and the chat server in front of it."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from playwright.sync_api import Browser, Error, sync_playwright

from pg_retrieve_chat.access import TestMode
from pg_retrieve_chat.app import create_app
from pg_retrieve_chat.config import Config

KEY = "start-key"
SCAN = "https://papers.example.org/pdf/scan"


@dataclass
class Services:
    calls: list[tuple[str, str, Any]] = field(default_factory=list)
    tokens: set[str | None] = field(default_factory=set)
    left: threading.Event = field(default_factory=threading.Event)
    url: str = ""
    text: str = "The mass is 12.4 kg [s1]."
    items: list[Any] = field(default_factory=list)
    chats: list[Any] = field(default_factory=list)
    me: dict[str, Any] = field(
        default_factory=lambda: {
            "subject": "id:kim", "display_name": "Kim Example", "email": "kim@example.org",
        }
    )  # fmt: skip
    personal: list[Any] = field(
        default_factory=lambda: [
            personal(1, "Laptop", last_used_at="2026-12-31T10:00:00+00:00"),
            personal(2, "Old", expires_at="2020-01-01T00:00:00+00:00"),
            personal(3, "Revoked", revoked_at="2026-12-01T00:00:00+00:00"),
            personal(4, "From the <b>CLI</b>", role_ceiling=None),
        ]
    )
    collections: list[Any] = field(
        default_factory=lambda: [
            collection("papers/widgets", 3),
            collection("papers/gadgets", 60),
            collection("wiki", 1, {"title": "text"}),
        ]
    )

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/v1/responses")
        async def ask(request: Request) -> Response:
            body = await self.record(request)
            if body["input"] == "busy":
                error = {"message": "a turn is running", "code": "conversation_busy"}
                return JSONResponse({"error": error}, 409)
            return StreamingResponse(self.stream(body["input"]), media_type="text/event-stream")

        @app.api_route("/{path:path}", methods=["GET", "POST", "DELETE"])
        async def other(request: Request, path: str) -> Any:
            body = await self.record(request)
            if path == "v1/models":
                return {"data": [{"id": "widgets"}]}
            if path == "v1/collections":
                return {"collections": self.collections}
            if path == "v1/me":
                return self.me
            if path.startswith("v1/me/tokens"):
                return self.token_call(request.method, path, body)
            if path == "v1/documents:list":
                return self.listed(body)
            if "documents/" in path and path.endswith("/outline"):
                return outline_of(path.removesuffix("/outline"))
            if "documents/" in path and "pages" not in request.query_params:
                return record_of(path)
            if "documents/" in path:
                return page_of(path, int(request.query_params["pages"]))
            if self.items and path.endswith("/items"):
                return {"data": self.items, "has_more": False}
            if path == "v1/conversations":
                return {"data": self.chats, "has_more": False}
            return {"path": path, "query": dict(request.query_params)}

        return app

    def token_call(self, method: str, path: str, body: Any) -> Any:
        if method == "GET":
            return {"tokens": self.personal}
        if method == "DELETE":
            number = int(path.rsplit("/", 1)[1])
            self.personal = [t for t in self.personal if t["id"] != number]
            return Response(status_code=204)
        if body["expires_in_days"] > 180:
            message = "expiry must be between 1 and 180 days"
            return JSONResponse({"error": "invalid", "message": message}, 422)
        new = personal(7, body["label"], role_ceiling=body["role_ceiling"])
        self.personal.append(new)
        return JSONResponse({**new, "token": "pgr_new-secret"}, 201)

    def listed(self, body: Any) -> Any:
        """Documents in pages of 50; the title filter and the collections count, as in the core."""
        names = body.get("collections") or [c["name"] for c in self.collections]
        found = [
            {"collection": c["name"], "doc_id": f"d{n}", "title": f"Paper {n} on $\\alpha$",
             "summary": "<b>Short</b>" if n == 1 else None, "fields": {"year": 1990 + n % 10}}
            for c in self.collections if c["name"] in names
            for n in range(1, c["documents"] + 1)
        ]  # fmt: skip
        words = body["filters"].get("title", "").lower()
        found = [d for d in found if words in d["title"].lower()]
        start = int(body.get("cursor", "0"))
        end = start + body["limit"]
        more = str(end) if end < len(found) else None
        return {"documents": found[start:end], "next": more}

    async def record(self, request: Request) -> Any:
        body = json.loads(await request.body() or "null")
        self.calls.append((request.method, request.url.path, body))
        self.tokens.add(request.headers.get("authorization"))
        assert "cookie" not in request.headers
        return body

    async def stream(self, question: str) -> AsyncIterator[str]:
        if question.startswith("page:"):
            for event in answer(self.text, broken=question == "page: broken"):
                yield f"data: {json.dumps(event)}\n\n"
            return
        try:
            yield 'event: a\ndata: {"n": 1}\n\n'
            if question == "slow":
                await asyncio.sleep(30)
            yield 'event: b\ndata: {"n": 2}\n\n'
        finally:
            if question == "slow":
                self.left.set()


def collection(name: str, documents: int, fields: dict[str, str] | None = None) -> dict[str, Any]:
    types = fields or {"title": "text", "year": "int", "kind": "keyword"}
    return {
        "name": name,
        "documents": documents,
        "fields": {n: {"type": t} for n, t in types.items()},
    }


def personal(number: int, label: str, **more: Any) -> dict[str, Any]:
    token = {
        "id": number, "label": label, "created_at": "2026-12-01T00:00:00+00:00",
        "expires_at": "2999-01-01T00:00:00+00:00", "last_used_at": None, "role_ceiling": "read",
        "collection_pattern": None, "revoked_at": None,
    }  # fmt: skip
    return token | more


WHOLE = "# Whole\n\nAll of it.\n\nThe Alpha widget has a mass of 12.4 kg."


def record_of(path: str) -> Any:
    name, doc = path.removeprefix("v1/collections/").split("/documents/")
    paged = name != "wiki"
    return {
        "collection": name, "doc_id": doc, "title": f"The record of {doc}", "version": "v1",
        "metadata": {"internal": "secret", "collaborations": ["WIDGET"], "year": 1999,
                     "abstract": "On $x^2$ and <b>more</b>."},
        "aliases": [f"doi:10.1234/{doc}", "arxiv:hep-ex/9901001"] if paged else [],
        "source": {"url": f"https://papers.example.org/pdf/{doc}"},
        "pages": [[1, 0]] if paged else None, "n_pages": {"long": 60, "drawn": 1}.get(doc, 4),
        "text": WHOLE,
    }  # fmt: skip


def outline_of(path: str) -> Any:
    def section(title: str, line: int, page: int | None, *children: Any) -> dict[str, Any]:
        pages = None if page is None else [page, page]
        return {"number": None, "title": title, "level": 2, "lines": [line, line + 9],
                "pages": pages, "chunks": ["c1"], "children": list(children)}  # fmt: skip

    if path.endswith("/long"):  # "Line 20." of page 37 is its line 42
        parts = [section("Abstract", 200, 2), section("Results $x^2$", 3700, 37,
                 section("Mass", 3742, 37)), section("End", 5900, 59)]  # fmt: skip
        return {"sections": [section("The record of long", 1, 1, *parts)]}
    if "/wiki/" in path:
        return {"sections": [section(t, n, None) for t, n in (("Whole", 1), ("B", 3), ("C", 5))]}
    return {"sections": [section("The record", 1, 1, section("Only one", 2, 1))]}


DRAWN = """Before.

![Image](../../figures/a/one.png)

![Lost](../figures/a/gone.png) ![Far](https://evil.example.org/x.png)
![Odd](//evil.example.org/y.png)

![Out](../../figures/a/../../secret.png) ![Text](figures/a/notes.txt) ![Linked](figures/a/link.png)

![Drawing](figures/a/plot.svg)
"""


def page_of(path: str, number: int) -> Any:
    doc = path.rsplit("/", 1)[1]
    if doc == "long" and number <= 60:  # pages of different heights
        more = "\n\n".join(f"Line {n}." for n in range(5 + number * 7 % 40))
        return {
            "text": f"This is page {number}.\n\n{more}",
            "lines": [number * 100, number * 100 + 99],
        }
    if number > 4:
        return JSONResponse({"error": "no_page", "message": f"no page {number}"}, 404)
    if doc == "drawn":
        return {"text": DRAWN, "lines": [1, 9]}
    if doc == "closed":
        return {"text": None, "text_limited": True, "lines": [1, 1]}
    text = f"This is page {number}.\n\nNothing of note.\n\nThe Alpha widget has a mass of 12.4 kg."
    return {"text": text, "lines": [10, 14], "query": {"pages": str(number)}}


def note(
    text: str, handle: str, doc: str, url: str = "https://doi.example.org/10.1/x", **more: Any
) -> dict[str, Any]:
    start = text.index(f"[{handle}]")
    source = {
        "handle": handle, "server": "core", "collection": "papers/widgets", "doc_id": doc,
        "pages": [3, 3], "lines": [10, 14], "heading_path": ["Results"], "rights": "unknown",
    }  # fmt: skip
    return {
        "type": "url_citation", "start_index": start, "end_index": start + len(handle) + 2,
        "title": "The $\\alpha$ widget", "url": url,
        "pg_retrieve": {**source, **more},
    }  # fmt: skip


def answer(text: str, *, broken: bool = False) -> Iterator[dict[str, Any]]:
    """The events of the agent for one step and one text."""
    where = {"output_index": 1, "content_index": 0}
    call = {
        "type": "mcp_call", "server_label": "core", "name": "search", "status": "completed",
        "arguments": '{"vec": ["mass of alpha"]}',
    }  # fmt: skip
    message = {"type": "message", "role": "assistant", "content": []}
    part = {"type": "output_text", "text": "", "annotations": []}
    yield {"type": "response.created", "response": {"conversation": {"id": "conv_1"}}}
    yield {"type": "response.output_item.added", "output_index": 0, "item": call}
    yield {"type": "response.output_item.added", "output_index": 1, "item": message}
    yield {"type": "response.content_part.added", **where, "part": part}
    for i in range(0, len(text), 7):
        yield {"type": "response.output_text.delta", **where, "delta": text[i : i + 7]}
    if broken:
        return
    notes = [note(text, "s1", "alpha")] if "[s1]" in text else []
    notes += [note(text, "s2", "closed")] if "[s2]" in text else []
    notes += [note(text, "s3", "scan", SCAN, pages=[1, 1])] if "[s3]" in text else []
    nowhere: dict[str, Any] = {"pages": None, "heading_path": []}
    notes += (
        [note(text, "s4", "site", collection="wiki", lines=[1, 5], **nowhere)]
        if "[s4]" in text
        else []
    )
    notes += [note(text, "s6", "code", server="code", pages=None)] if "[s6]" in text else []
    notes += [note(text, "s5", "beta", "", lines=None, **nowhere)] if "[s5]" in text else []
    done = {**message, "content": [{**part, "text": text, "annotations": notes}]}
    body = {"status": "completed", "output": [call, done]}
    yield {"type": "response.completed", "response": body}


@contextmanager
def serve(app: FastAPI, port: int = 0) -> Iterator[str]:
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=1))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve([sock])), daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < deadline
        assert thread.is_alive()
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()


def configuration(url: str) -> Config:
    return Config.model_validate(
        {
            "agent": {"url": url},
            "core": {"url": url},
            "documents": {
                "filters": [
                    {"field": "year", "label": "Year"},
                    {"field": "kind", "label": "Kind", "values": ["note", "thesis"]},
                ]
            },
            "pdf_sites": ["https://papers.example.org/pdf/"],
            "library_access": [
                {"label": "Library", "template": "https://proxy.example.org/login?url={url}"}
            ],
        }
    )


@pytest.fixture
def services() -> Iterator[Services]:
    fake = Services()
    with serve(fake.app()) as url:
        fake.url = url
        yield fake


@pytest.fixture
def chat(services: Services) -> Iterator[str]:
    with serve(create_app(configuration(services.url), TestMode("the-token", KEY))) as url:
        yield url


@pytest.fixture
def client(chat: str) -> Iterator[httpx2.Client]:
    """A browser that has opened the first address."""
    with httpx2.Client(base_url=chat, headers={"origin": chat}, follow_redirects=True) as c:
        assert c.get("/", params={"key": KEY}).status_code == 200
        yield c


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Error:
            if os.environ.get("PGC_TEST_REQUIRE_BROWSER"):
                raise
            pytest.skip("no browser: uv run playwright install chromium-headless-shell")
        yield browser
        browser.close()
