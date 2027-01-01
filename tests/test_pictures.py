"""Figures in the text of a source (docs/spec.md 3.1, 6)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2
import pytest
from conftest import KEY, Services, configuration, note, serve
from playwright.sync_api import Browser, expect

from pg_retrieve_chat import pictures
from pg_retrieve_chat.access import TestMode
from pg_retrieve_chat.app import create_app
from pg_retrieve_chat.config import Config

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082"
)

SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"
  onload="document.title = 'run'">
<style>rect { fill: red }</style><rect width="40" height="20"/>
<image href="https://evil.example.org/seen.png" width="1" height="1"/>
<script>document.documentElement.setAttribute("class", "run"); fetch("/chat/session")</script>
</svg>"""


@pytest.fixture
def drawn(services: Services, tmp_path: Path) -> Iterator[str]:
    folder = tmp_path / "kb"
    (folder / "figures/a").mkdir(parents=True)
    (folder / "figures/a/one.png").write_bytes(PNG)
    (folder / "figures/a/other.png").write_bytes(PNG)
    (folder / "figures/a/plot.svg").write_text(SVG)
    (folder / "figures/a/notes.txt").write_text("no picture")
    (tmp_path / "secret.png").write_bytes(PNG)
    (folder / "figures/a/link.png").symlink_to(tmp_path / "secret.png")
    given = configuration(services.url).model_dump()
    given["documents"]["pictures"] = folder
    with serve(create_app(Config.model_validate(given), TestMode("the-token", KEY))) as url:
        yield url


def test_only_what_the_text_shows(drawn: str) -> None:
    path = "/chat/pictures/papers/widgets/drawn"
    with httpx2.Client(base_url=drawn) as client:
        one: dict[str, str | int] = {"page": 1, "link": "../../figures/a/one.png"}
        assert client.get(path, params=one).status_code == 401
        client.get("/", params={"key": KEY})
        found = client.get(path, params=one)
        assert (found.status_code, found.headers["content-type"]) == (200, "image/png")
        assert found.content == PNG
        assert found.headers["x-content-type-options"] == "nosniff"
        assert found.headers["content-security-policy"].endswith("; sandbox")
        drawing = client.get(path, params={"page": 1, "link": "figures/a/plot.svg"})
        assert drawing.headers["content-type"] == "image/svg+xml"
        for link in (
            "figures/a/other.png",  # there, but not in the text
            "../figures/a/gone.png",
            "https://evil.example.org/x.png",
            "../../figures/a/../../secret.png",
            "figures/a/notes.txt",
            "figures/a/link.png",  # leads out of the folder
        ):
            assert client.get(path, params={"page": 1, "link": link}).status_code == 404, link
        # the same link for a page or a document whose text the user does not get
        assert client.get(path, params={**one, "page": 9}).status_code == 404
        closed = path.replace("drawn", "closed")
        assert client.get(closed, params=one).status_code == 404


def test_without_a_folder(client: httpx2.Client) -> None:
    link: dict[str, str | int] = {"page": 1, "link": "../../figures/a/one.png"}
    assert client.get("/chat/pictures/papers/widgets/drawn", params=link).status_code == 404
    assert client.get("/chat/session").json()["pictures"] is False


def test_a_folder_that_hangs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(pictures, "SECONDS", 0.05)
    monkeypatch.setattr(pictures.Pictures, "_read", lambda *_: time.sleep(0.5))
    started = time.monotonic()
    # in a thread of its own: the browser tests leave a loop running in this one
    with ThreadPoolExecutor(1) as other:
        read = pictures.Pictures(tmp_path).read("a.png")
        assert other.submit(asyncio.run, read).result() is None
    assert time.monotonic() - started < 0.4


def test_figures_in_the_panel(browser: Browser, drawn: str, services: Services) -> None:
    text = "See ![x](figures/a/one.png) [s1]."
    services.items = [
        {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Q"}]},
        {
            "type": "message", "role": "assistant",
            "content": [{
                "type": "output_text", "text": text,
                "annotations": [note(text, "s1", "drawn", pages=[1, 1])],
            }],
        },
    ]  # fmt: skip
    services.chats = [{"id": "conv_1", "metadata": {"title": "Drawn"}}]
    context = browser.new_context(viewport={"width": 1300, "height": 800})
    page = context.new_page()
    page.set_default_timeout(5000)
    foreign: list[str] = []
    page.on("request", lambda r: None if r.url.startswith((drawn, "blob:")) else foreign.append(""))
    page.goto(f"{drawn}/?key={KEY}")
    page.click("#list button >> text=Drawn")
    page.click(".a .c")
    figures = page.locator(".side .figure")
    expect(figures).to_have_count(8)
    expect(figures.locator("img")).to_have_count(2)  # the others failed or were never asked for
    page.wait_for_function("() => document.querySelector('.side img').naturalWidth === 1")
    expect(figures.nth(1)).to_have_text("[Figure: Lost]")
    expect(figures.nth(2)).to_have_text("[Figure: Far]")
    expect(page.locator(".a img")).to_have_count(0)  # an answer shows none
    expect(page.locator(".a .figure")).to_have_text("[Figure: x]")
    page.wait_for_function("() => document.querySelectorAll('.side img')[1].naturalWidth === 40")

    # opened by itself: drawn, but nothing of it runs or is loaded
    calls: list[str] = []
    context.on("requestfinished", lambda r: calls.append(r.url))
    blocked: list[str | None] = []
    context.on("requestfailed", lambda r: blocked.append(r.failure))
    with context.expect_page() as opened:
        figures.nth(7).locator("a").click()
    alone = opened.value
    alone.wait_for_load_state()
    alone.wait_for_timeout(300)
    root = alone.locator("svg")
    expect(root).to_be_visible()
    assert root.get_attribute("class") is None
    assert alone.title() != "run"
    assert [c for c in calls if "/chat/pictures/" not in c and not c.endswith("favicon.ico")] == []
    assert blocked == ["csp"]  # the picture from elsewhere never left the browser
    assert foreign == []
    context.close()
