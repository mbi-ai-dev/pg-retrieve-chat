"""The topic browser (docs/spec.md 3.2): the file, the calls and the page."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from conftest import KEY, Services, collection, configuration, serve
from playwright.sync_api import Browser, Page, expect

from pg_retrieve_chat.access import TestMode
from pg_retrieve_chat.app import create_app
from pg_retrieve_chat.config import Config
from pg_retrieve_chat.topics import read_topics

TREE: list[dict[str, Any]] = [
    {"id": "energy", "title": "Energy"},
    {
        "id": "energy/storage", "parent": "energy", "title": "Storage", "related": ["salts"],
        "description": "Batteries & heat stores", "page": {"collection": "wiki", "doc_id": "st"},
    },
    {"id": "cells", "parent": "energy/storage", "title": "Zellen für <b>Autos</b>"},
    {"id": "salts", "title": "Salts"},
]  # fmt: skip


def written(folder: Path, topics: list[dict[str, Any]]) -> Path:
    file = folder / "topics.json"
    file.write_text(json.dumps({"topics": topics}))
    return file


@pytest.mark.parametrize(
    ("topics", "said"),
    [
        ([], "at least 1"),
        ([{"id": "a", "title": "A"}, {"id": "a", "title": "B"}], "'a' is used twice"),
        ([{"id": "a", "title": "A", "parent": "b"}], "'b', which does not exist"),
        ([{"id": "a", "title": "A", "related": ["b"]}], "'b', which does not exist"),
        ([{"id": "a", "title": "A", "related": ["a"]}], "related to itself"),
        ([{"id": "a", "title": "A", "parent": "a"}], "in a loop"),
        (
            [{"id": "a", "title": "A", "parent": "b"}, {"id": "b", "title": "B", "parent": "a"}],
            "in a loop",
        ),
        ([{"id": "a", "title": "A", "colour": "red"}], "Extra inputs"),
        ([{"id": " a", "title": "A"}], "pattern"),
    ],
)
def test_a_wrong_file_is_refused(tmp_path: Path, topics: list[Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        read_topics(written(tmp_path, topics))


def test_a_topic_and_those_below(tmp_path: Path) -> None:
    tree = read_topics(written(tmp_path, TREE))
    assert tree.below("energy") == ["energy", "energy/storage", "cells"]
    assert (tree.below("cells"), tree.below("no")) == (["cells"], [])


@pytest.fixture
def topical(services: Services, tmp_path: Path) -> Iterator[str]:
    fields = {"title": "text", "year": "int", "subjects": "keyword[]"}
    services.collections[0] = collection("papers/widgets", 3, fields)
    given = configuration(services.url).model_dump()
    given["documents"]["filters"].append({"field": "subjects", "label": "Subject", "values": []})
    given["topics"] = {"file": written(tmp_path, TREE), "field": "subjects"}
    with serve(create_app(Config.model_validate(given), TestMode("the-token", KEY))) as url:
        yield url


def test_calls(topical: str, services: Services) -> None:
    with httpx2.Client(base_url=topical, headers={"origin": topical}) as client:
        assert client.get("/chat/topics").status_code == 401
        client.get("/", params={"key": KEY})
        assert client.get("/chat/topics").json() == {"topics": TREE}
        assert client.get("/chat/session").json()["topics"] == "subjects"
        found = client.get("/chat/documents", params={"topic": "energy/storage", "title": "a"})
        assert found.status_code == 200
        assert services.calls[-1][2]["filters"] == {
            "subjects": ["energy/storage", "cells"],
            "title": "a",
        }
        assert client.get("/chat/documents?topic=no").status_code == 404
        assert client.get("/chat/documents?topic=cells&subjects=x").status_code == 422


def test_without_topics(client: httpx2.Client) -> None:
    assert client.get("/chat/session").json()["topics"] is None
    assert client.get("/chat/topics").status_code == 404
    assert client.get("/chat/documents?topic=energy").status_code == 422


@pytest.fixture
def page(browser: Browser, topical: str) -> Iterator[Page]:
    context = browser.new_context(viewport={"width": 1300, "height": 800})
    page = context.new_page()
    page.set_default_timeout(5000)
    wrong: list[str] = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.on("console", lambda m: wrong.append(m.text) if "Content Security" in m.text else None)
    page.goto(f"{topical}/?key={KEY}")
    expect(page.locator(".eg h2")).to_be_visible()
    yield page
    assert wrong == []
    context.close()


def asked(services: Services) -> Any:
    return [c[2] for c in services.calls if c[1] == "/v1/documents:list"][-1]["filters"]


def test_tree_and_topic_page(page: Page, services: Services) -> None:
    page.click("#to-topics")
    here, body = page.locator("#nav .folders:visible"), page.locator("#topics")
    expect(body.locator("h2")).to_have_text("All topics")
    expect(body.locator(".inner li")).to_have_text(["Energy", "Salts"])
    here.get_by_role("button", name="Open Energy").click()
    here.locator("text=Storage").click()
    expect(body.locator("h2")).to_have_text("Storage")
    expect(body.locator(".about-topic").first).to_have_text("Batteries & heat stores")
    expect(body.locator("details")).to_contain_text("All of it.")
    expect(body.locator(".inner li")).to_have_text(["Zellen für <b>Autos</b>", "Salts"])
    expect(body.locator(".docs li")).to_have_count(50)
    assert asked(services) == {"subjects": ["energy/storage", "cells"]}
    expect(body.locator(".filters")).not_to_contain_text("Subject")
    body.get_by_label("Year from").fill("1992")
    expect(body.locator(".active button")).to_have_count(1)
    page.wait_for_timeout(200)
    assert asked(services) == {"subjects": ["energy/storage", "cells"], "year": {"from": 1992}}
    page.reload()
    expect(body.locator(".active button")).to_have_count(1)
    body.locator(".docs a >> nth=0").click()
    expect(page.locator(".side:visible h2")).to_have_text("The record of d1")
    page.click("#to-topics")
    expect(page.locator(".side:visible")).to_have_count(0)
    body.locator(".inner >> text=Salts").click()
    expect(body.locator(".inner li")).to_have_text(["Storage"])  # the link goes both ways
    page.go_back()
    expect(body.locator("h2")).to_have_text("Storage")


def test_finding_topics(page: Page) -> None:
    ask = page.locator("#ask")
    ask.fill("/topics FUR")
    page.keyboard.press("Enter")
    hits = page.locator("#topics .found li")
    expect(hits).to_have_count(1)
    expect(hits).to_contain_text("Zellen für <b>Autos</b>")
    expect(hits).to_contain_text("Energy \u203a Storage")
    page.get_by_label("Find a topic").fill("nothing like it")
    expect(page.locator("#topics [role=status]")).to_have_text("No topic has this name.")
    page.get_by_label("Find a topic").fill("salt")
    hits.locator("a").click()
    expect(page.locator("#topics h2")).to_have_text("Salts")
    expect(page.get_by_label("Find a topic")).to_have_value("")
    page.goto(page.url.split("#")[0] + "#/topics/gone")
    expect(page.locator("#topics h2")).to_have_text("There is no such topic")


def test_graph_of_topics(page: Page) -> None:
    page.evaluate("""() => {
        const pen = CanvasRenderingContext2D.prototype, stroke = pen.stroke;
        window.dashed = 0;
        pen.stroke = function () {
            window.dashed += this.getLineDash().length > 0;
            return stroke.call(this);
        };
    }""")
    page.fill("#ask", "/graph")
    page.keyboard.press("Enter")
    canvas = page.locator("#graph canvas")
    expect(canvas).to_be_visible()
    expect(page.locator("#graph .beside")).to_have_count(0)
    spot = """(canvas, name) => {
        const box = canvas.getBoundingClientRect();
        for (let x = 4; x < box.width; x += 6) for (let y = 4; y < box.height; y += 6) {
            canvas.dispatchEvent(new MouseEvent("mousemove", {
                clientX: box.x + x, clientY: box.y + y }));
            if (canvas.title === name) return { x: x + 1, y: y + 1 };
        }
        return null;
    }"""
    page.wait_for_function("() => document.querySelector('#graph canvas').width > 300")
    page.wait_for_timeout(100)
    assert page.evaluate("window.dashed") == 0
    canvas.click(position=canvas.evaluate(spot, "Salts"))
    expect(page.locator("#graph .beside h2")).to_have_text("Salts")
    page.wait_for_function(
        "() => window.dashed > 0"
    )  # links between topics, of the selected one only
    assert page.url.endswith("#/graph/salts")
    expect(page.locator("#nav")).to_be_hidden()
    page.wait_for_timeout(200)
    before = canvas.evaluate(spot, "Energy")
    box = canvas.bounding_box()
    assert box
    page.mouse.move(box["x"] + 10, box["y"] + 10)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 40, steps=4)
    page.mouse.up()
    page.wait_for_timeout(100)
    after = canvas.evaluate(spot, "Energy")
    assert abs(after["x"] - before["x"] - 50) <= 12
    page.get_by_role("button", name="Show all").click()
    page.click("#menu")
    page.locator("#nav .folders:visible >> text=Energy").click()
    expect(page.locator("#graph .beside h2")).to_have_text("Energy")
    expect(page.locator("#nav")).to_be_hidden()
    page.get_by_role("link", name="Show in the tree").click()
    expect(page.locator("#topics h2")).to_have_text("Energy")
    expect(canvas).to_be_hidden()
    page.click("#to-graph")  # as it was
    expect(page.locator("#graph .beside h2")).to_have_text("Energy")
    page.get_by_label("Close topic").click()
    expect(page.locator("#graph .beside")).to_have_count(0)
    box = canvas.bounding_box()
    assert box
    assert (box["x"], box["width"]) == (0, 1300)


def test_topics_on_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    page.reload()
    page.click("#to-topics")
    page.click("#topics .inner >> text=Energy")
    page.click("#topics .inner >> text=Storage")
    expect(page.locator("#topics .docs li")).to_have_count(50)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    page.get_by_role("link", name="Show in the graph").click()
    expect(page.locator("#graph canvas")).to_be_visible()
    expect(page.locator("#graph .beside h2")).to_have_text("Storage")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
