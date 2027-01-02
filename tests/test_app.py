from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor

import httpx2
import pytest
from conftest import KEY, WHOLE, Services

from pg_retrieve_chat.app import Events, web_address


def test_nothing_without_the_key(chat: str, services: Services) -> None:
    with httpx2.Client(base_url=chat) as c:
        for path in ("/", "/?key=wrong", "/chat/session", "/static/index.html"):
            assert c.get(path).status_code == 401
        for path in ("/health", "/ready"):
            assert c.get(path).json() == {"status": "ok"}
        first = c.get("/", params={"key": KEY})
        assert (first.status_code, first.headers["location"]) == (303, "/")
        assert "HttpOnly" in first.headers["set-cookie"]
    assert services.calls == []


def test_the_page_never_sees_the_token(client: httpx2.Client, services: Services) -> None:
    session = client.get("/chat/session")
    assert session.json()["agents"] == ["widgets"]
    assert "the-token" not in session.text + str(session.headers)
    assert services.tokens == {"Bearer the-token"}


def test_a_question_is_streamed(client: httpx2.Client, services: Services) -> None:
    asked = {"model": "widgets", "input": "How heavy?", "conversation": "conv_1"}
    answer = client.post("/chat/responses", json=asked)
    assert answer.headers["content-type"].startswith("text/event-stream")
    assert answer.text == 'event: a\ndata: {"n": 1}\n\nevent: b\ndata: {"n": 2}\n\n'
    assert services.calls[-1][2] == {**asked, "stream": True, "store": True}


def test_leaving_ends_the_turn(client: httpx2.Client, services: Services) -> None:
    with client.stream("POST", "/chat/responses", json={"model": "w", "input": "slow"}) as answer:
        pieces = answer.iter_text()  # kept, since the stream ends when it is thrown away
        assert "1" in next(pieces)  # the first event arrives before the last is made
        assert not services.left.is_set()
    assert services.left.wait(5)


def test_leaving_at_once_ends_the_turn() -> None:
    class Agent(httpx2.AsyncByteStream):
        closed = False

        async def __aiter__(self) -> AsyncIterator[bytes]:
            await asyncio.sleep(30)
            yield b""

        async def aclose(self) -> None:
            await asyncio.sleep(0)
            self.closed = True

    async def gone() -> dict[str, str]:
        return {"type": "http.disconnect"}

    async def send(_message: object) -> None:
        pass

    agent = Agent()
    answer = Events(httpx2.Response(200, stream=agent))
    assert answer.headers["connection"] == "close"  # or a browser keeps it for five seconds
    with ThreadPoolExecutor() as pool:  # the browser tests have a loop running in this thread
        pool.submit(asyncio.run, answer({"type": "http"}, gone, send)).result(10)
    assert agent.closed


def test_errors_have_one_form(client: httpx2.Client) -> None:
    busy = client.post("/chat/responses", json={"model": "w", "input": "busy"})
    assert (busy.status_code, busy.json()["error"]["code"]) == (409, "conversation_busy")
    gone = client.get("/chat/documents/papers/widgets/alpha", params={"page": 9})
    assert (gone.status_code, gone.json()["error"]["code"]) == (404, "no_page")


def test_conversations_and_documents(client: httpx2.Client, services: Services) -> None:
    client.get("/chat/conversations")
    client.get("/chat/conversations/conv_1/items")
    client.post("/chat/conversations/conv_1", json={"title": "Masses"})
    client.delete("/chat/conversations/conv_1")
    page = client.get("/chat/documents/papers/widgets/alpha", params={"page": 3}).json()
    assert services.calls == [
        ("GET", "/v1/conversations", None),
        ("GET", "/v1/conversations/conv_1/items", None),
        ("POST", "/v1/conversations/conv_1", {"metadata": {"title": "Masses"}}),
        ("DELETE", "/v1/conversations/conv_1", None),
        ("GET", "/v1/collections/papers/widgets/documents/alpha", None),
    ]
    assert page["query"] == {"pages": "3"}


def test_the_list_of_documents(client: httpx2.Client, services: Services) -> None:
    found = client.get("/chat/collections").json()["collections"]
    assert found[0] == {
        "name": "papers/widgets", "description": "", "documents": 3,
        "fields": {"title": "text", "year": "int", "kind": "keyword"},
    }  # fmt: skip
    wanted = {"folder": "papers", "title": "alpha", "year.from": "1990", "kind": "note"}
    listed = client.get("/chat/documents", params={**wanted, "sort": "-year"}).json()
    assert services.calls[-1] == (
        "POST",
        "/v1/documents:list",
        {
            "limit": 50, "sort": "-year", "collections": ["papers/widgets", "papers/gadgets"],
            "filters": {"title": "alpha", "year": {"from": 1990}, "kind": "note"},
        },
    )  # fmt: skip
    assert (len(listed["documents"]), listed["next"]) == (50, "50")
    client.get("/chat/documents", params={"cursor": "50"})
    assert services.calls[-1][2] == {"limit": 50, "sort": "title", "filters": {}, "cursor": "50"}


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("folder=paper", 404),  # the beginning of a name is not a folder
        ("folder=papers/*", 404),
        ("authors=Curie", 422),
        ("year.any=1", 422),
        ("year=1990&year.from=1", 422),
        ("kind=a&kind=b", 422),
        ("title=", 422),
        ("sort=rights", 422),
        ("limit=1000", 422),
    ],
)
def test_lists_that_are_refused(
    client: httpx2.Client, services: Services, query: str, status: int
) -> None:
    assert client.get(f"/chat/documents?{query}").status_code == status
    assert not [c for c in services.calls if c[0] == "POST"]


def test_opening_a_document_from_the_list(client: httpx2.Client) -> None:
    assert client.get("/chat/documents/papers/widgets/alpha").json() == {
        "collection": "papers/widgets", "doc_id": "alpha", "title": "The record of alpha",
        "version": "v1", "rights": None, "url": "https://papers.example.org/pdf/alpha",
        "abstract": "On $x^2$ and <b>more</b>.",
        "sections": [{"title": "Only one", "depth": 0, "line": 2, "page": 1}],
        "total_pages": 4, "paged": True, "text": None,
        "reference": {
            "line": "WIDGET Collaboration (1999), arXiv:hep-ex/9901001, doi:10.1234/alpha",
            "publisher": "https://doi.org/10.1234/alpha",
            "bibtex": (
                "@misc{alpha,\n  author = {{WIDGET}},\n  collaboration = {WIDGET},\n"
                "  title = {{The record of alpha}},\n  year = {1999},\n"
                "  eprint = {hep-ex/9901001},\n  archivePrefix = {arXiv},\n"
                "  doi = {10.1234/alpha}\n}\n"
            ),
        },
    }  # fmt: skip
    whole = client.get("/chat/documents/wiki/start").json()
    assert (whole["paged"], whole["text"]) == (False, WHOLE)


def test_web_addresses() -> None:
    links = ["https://doi.example.org/{doi}", "{url}"]
    assert web_address(links, {"url": "https://a.example.org", "doi": "1/{url}"}) == (
        "https://doi.example.org/1/{url}"
    )
    assert web_address(links, {"url": "javascript:alert(1)"}) is None
    assert web_address(links, None) is None


@pytest.mark.parametrize(
    "path",
    [
        "/chat/me/tokens",
        "/chat/tokens",
        "/v1/models",
        "/chat/conversations/a.b/items",
        "/chat/conversations/..%2f..%2fme/items",
        "/chat/documents/papers/%2e%2e/%2e%2e/me?page=1",
        "/chat/documents/papers/a%3Fpages=2?page=1",
    ],
)
def test_other_paths_go_nowhere(client: httpx2.Client, services: Services, path: str) -> None:
    assert client.get(path).status_code == 404
    assert services.calls == []


def test_changes_only_from_the_page(client: httpx2.Client, services: Services) -> None:
    for origin in ("https://evil.example.org", "null"):
        answer = client.delete("/chat/conversations/conv_1", headers={"origin": origin})
        assert answer.status_code == 403
    more = {"model": "w", "input": "x", "tools": []}
    assert client.post("/chat/responses", json=more).status_code == 422
    assert services.calls == []


def test_the_browser_may_load_only_what_is_ours(client: httpx2.Client) -> None:
    page = client.get("/")
    rules = page.headers["content-security-policy"]
    assert "connect-src 'self' https://papers.example.org;" in rules
    assert "unsafe" not in rules
    assert "'none'" in rules.split(";")[0]
    for address in re.findall(r'(?:src|href)="([^"]+)"', page.text):
        assert client.get(address).status_code == 200, address


def test_a_service_that_is_down(services: Services) -> None:
    from conftest import configuration, serve

    from pg_retrieve_chat.access import TestMode
    from pg_retrieve_chat.app import create_app

    with serve(create_app(configuration("http://127.0.0.1:9"), TestMode("t", KEY))) as url:
        answer = httpx2.get(f"{url}/chat/session", cookies={"pg_retrieve_chat_test": KEY})
    assert (answer.status_code, answer.json()["error"]["code"]) == (502, "unavailable")
