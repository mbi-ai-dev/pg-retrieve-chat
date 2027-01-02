"""The page in a real browser. Skipped where no browser is installed for Playwright."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import KEY, SCAN, Services, configuration, serve
from playwright.sync_api import Browser, Locator, Page, expect

from pg_retrieve_chat.access import TestMode
from pg_retrieve_chat.app import create_app
from pg_retrieve_chat.config import Config


@pytest.fixture
def page(browser: Browser, chat: str) -> Iterator[Page]:
    """The opened page; at the end nothing was fetched elsewhere and no script failed."""
    context = browser.new_context(viewport={"width": 1300, "height": 800})
    page = context.new_page()
    page.set_default_timeout(5000)
    wrong: list[str] = []
    page.on("request", lambda r: None if r.url.startswith((chat, "blob:")) else wrong.append(r.url))
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.goto(f"{chat}/?key={KEY}")
    expect(page.locator(".eg h2")).to_be_visible()
    assert KEY not in page.url
    yield page
    assert wrong == []
    context.close()


def pdf_of_pictures() -> bytes:
    """One page: a black CCITT picture on its left half, a black JPEG 2000 one on its right."""
    ccitt = bytes.fromhex("26a2fffc00400400")  # group 4, 8 by 8
    jpx = bytes.fromhex(
        "ff4fff51002900000000000800000008000000000000000000000008000000080000000000000000000107"
        "0101ff52000c00000001000004040001ff5c00044040ff640025000143726561746564206279204f70656e"
        "4a5045472076657273696f6e20322e352e34ff90000a0000000000160001ff93df8028115054a36fffd9"
    )
    inline = b"/W 8 /H 8 /BPC 1 /CS /G /F /CCF /DP <</K -1 /Columns 8 /Rows 8>>"
    content = b"q 50 0 0 100 0 0 cm BI %s ID %s EI Q q 50 0 0 100 50 0 cm /J Do Q" % (inline, ccitt)
    picture = (
        b"/Type/XObject/Subtype/Image/Width 8/Height 8/BitsPerComponent 8/ColorSpace/DeviceGray"
    )
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]/Contents 4 0 R"
        b"/Resources<</XObject<</J 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(content), content),
        b"<<%s/Filter/JPXDecode/Length %d>>stream\n%s\nendstream" % (picture, len(jpx), jpx),
    ]
    return pdf_of(objects)


def pdf_of_pages(count: int) -> bytes:
    """Empty pages, each twice as high as wide."""
    kids = b" ".join(b"%d 0 R" % (n + 3) for n in range(count))
    return pdf_of(
        [
            b"<</Type/Catalog/Pages 2 0 R>>",
            b"<</Type/Pages/Kids[%s]/Count %d>>" % (kids, count),
            *[b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 200]>>"] * count,
        ]
    )


def pdf_of(objects: list[bytes]) -> bytes:
    pdf, places = b"%PDF-1.5\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(pdf))
        pdf += b"%d 0 obj%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % place for place in places)
    size = len(objects) + 1
    end = b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (size, len(pdf))
    return pdf + b"xref\n0 %d\n0000000000 65535 f \n%s%s" % (size, table, end)


def at_page(pager: Locator, number: int, total: int = 4) -> None:
    expect(pager.locator("input")).to_have_value(str(number))
    expect(pager).to_contain_text(f"of {total}")


def arrived(page: Page, services: Services) -> None:
    """Wait for the question to reach the agent; before, there is no answer to stop."""
    for _ in range(50):
        if any(path == "/v1/responses" for _, path, _ in services.calls):
            return
        page.wait_for_timeout(100)
    raise AssertionError("the question did not arrive")


def ask(page: Page, question: str = "page: x") -> None:
    page.fill("#ask", question)
    page.keyboard.press("Enter")


def test_a_failed_step_says_what_and_why(page: Page) -> None:
    def read(arguments: str, error: str | None) -> dict[str, Any]:
        return {
            "type": "mcp_call", "server_label": "core", "name": "get_document",
            "status": "failed", "arguments": arguments, "output": None,
            "error": {"type": "mcp_tool_execution_error", "content": error},
        }  # fmt: skip

    section = '{"doc_id": "ins1", "section": ["7.2", "8.5"]}'
    steps = [
        read(section, 'no_section: no section <b>7.2</b> {"available": ["1"]}'),
        read('{"doc_id": "ins1", "pages": {"from": 3, "to": 4}}', "no_page: no page 3"),
        read('{"doc_id": "<img src=x>", "section": 7.1}', "constructor: secret words"),
        read("not JSON", None),
    ]
    body = {"status": "completed", "output": steps}
    event = {"type": "response.completed", "response": body}
    page.route(
        "**/chat/responses",
        lambda route: route.fulfill(
            content_type="text/event-stream", body=f"data: {json.dumps(event)}\n\n"
        ),
    )
    ask(page)
    expect(page.locator(".a li.failed")).to_have_text([
        "Reading ins1, section 7.2, 8.5 (failed: no such section)",
        "Reading ins1, pages 3\N{EN DASH}4 (failed: no such page)",
        "Reading <img src=x>, section 7.1 (failed)",
        "Reading (failed)",
    ])  # fmt: skip


def test_a_question_an_answer_and_its_source(page: Page) -> None:
    ask(page)
    expect(page.locator(".a summary")).to_have_text("1 step")
    expect(page.locator(".a li").first).to_have_text("Searched: mass of alpha")
    expect(page.locator(".src i")).to_have_text("alpha:3")
    expect(page.locator(".src .katex")).to_have_count(1)  # the formula in the title
    page.click(".a .c")
    expect(page.locator(".side .doc .lit")).to_have_text("The Alpha widget has a mass of 12.4 kg.")
    at_page(page.locator(".side .page"), 3)
    expect(page.locator(".side .tab-pdf")).to_be_disabled()  # the link is not a PDF we may load
    page.click(".side .forward")
    expect(page.locator(".side .doc")).to_contain_text("This is page 4.")
    at_page(page.locator(".side .page"), 4)
    expect(page.locator(".side .forward")).to_be_disabled()


def test_a_closed_document_offers_ways_to_get_it(page: Page, services: Services) -> None:
    services.text = "The mass is 17.9 kg [s2]."
    ask(page)
    page.click(".a .c")
    ways = page.locator(".side .doc .no a")
    expect(ways).to_have_count(2)
    assert [w.get_attribute("href") for w in ways.all()] == [
        "https://doi.example.org/10.1/x",
        "https://proxy.example.org/login?url=https://doi.example.org/10.1/x",
    ]
    expect(page.locator(".side .doc")).to_contain_text("Look for page 3, section “Results”.")


def test_reference_of_a_source(page: Page) -> None:
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    ask(page)
    page.click(".a .c")
    line = "WIDGET Collaboration (1999), arXiv:hep-ex/9901001, doi:10.1234/alpha"
    expect(page.locator(".side .reference span")).to_have_text(line)
    publisher = page.locator(".side .publisher")
    expect(publisher).to_have_attribute("href", "https://doi.org/10.1234/alpha")
    expect(publisher).to_have_attribute("target", "_blank")
    page.get_by_role("button", name="Copy reference as BibTeX").click()
    expect(page.locator("#toast")).to_have_text("Copied as BibTeX.")
    assert page.evaluate("navigator.clipboard.readText()").startswith("@misc{alpha,")
    page.click("#to-chat")
    page.get_by_role("button", name="Copy answer with sources").click()
    expect(page.locator("#toast")).to_have_text("Copied.")


def test_sources_without_a_page(page: Page, services: Services) -> None:
    services.text = "The Alpha widget has a mass of 12.4 kg [s4]. It is heavy [s5]."
    ask(page)
    expect(page.locator(".src i")).to_have_text(["site", "beta"])
    page.click(".src button >> nth=0")  # a document without pages: its whole text
    expect(page.locator(".side .page")).to_have_text("Whole text")
    expect(page.locator(".side .doc .lit")).to_have_text("The Alpha widget has a mass of 12.4 kg.")
    page.click("#to-chat")
    page.click(".src button >> nth=1")  # one with pages
    side = page.locator(".side:visible")
    at_page(side.locator(".page"), 1)
    expect(side.locator(".doc-place")).to_contain_text("The cited page is not known")
    expect(side.locator(".doc")).to_contain_text("This is page 1.")
    expect(side.locator(".tab-pdf")).to_be_enabled()  # the citation had no address
    side.locator(".forward").click()
    expect(side.locator(".doc")).to_contain_text("This is page 2.")


def test_harmful_text_does_nothing(page: Page, services: Services) -> None:
    services.text = (
        "<img src=x onerror=alert(1)> ![secret](https://evil.example.org/?q=secret) "
        "[click](javascript:alert(1)) [good](https://evil.example.org/a) "
        "<script>alert(1)</script> $\\href{javascript:alert(1)}{x}$ "
        "$\\includegraphics{https://evil.example.org/p.png}$ \ue0007\ue001 [s1]"
    )
    ask(page)
    expect(page.locator(".act")).to_be_visible()
    text = page.locator(".a .md")
    expect(text.locator("img, script")).to_have_count(0)
    links = [a.get_attribute("href") for a in text.locator("a").all()]
    assert links == ["https://evil.example.org/a"]
    expect(text).to_contain_text("good (evil.example.org)")
    expect(text).to_contain_text("[Figure: secret]")
    expect(text.locator(".c")).to_have_count(1)


def test_formulas_and_money(page: Page, services: Services) -> None:
    services.text = "🙂 $x^2$ and \\(y\\)\n\n$$\nz = 1\n$$\n\nIt costs $5 and then $6 [s1]."
    ask(page)
    expect(page.locator(".act")).to_be_visible()
    expect(page.locator(".a .md .katex")).to_have_count(3)
    expect(page.locator(".a .md p").last).to_have_text("It costs $5 and then $6 1.")


def test_latex_of_common_packages(page: Page, services: Services) -> None:
    formulas = [
        r"$X+\mbox{(any number)}$",
        r"$5\text{\times}{10}^{-10}$",
        r"$\uppi$",
        r"$\absolutevalue{p}$",
        r"$\derivative*{E}{t}=\derivative{E}{t}$",
        r"$\color[rgb]{0,0,0}\begin{array}[]{cc}1&2\end{array}$",
        r"$\gdef\mbox#1{\undefined}$",  # stays in its own formula
        r"$\mbox{last}$",
    ]
    services.text = (
        "\n\n".join(formulas) + "\n\nIt is 1.7 $\\pm$1.1 for $\\eta $ and $ 2\\pi $ and $5-$6 [s1]."
    )
    ask(page)
    expect(page.locator(".act")).to_be_visible()
    text = page.locator(".a .md")
    expect(text.locator(".katex")).to_have_count(len(formulas) + 3)
    expect(text.locator(".katex-error")).to_have_count(0)
    # an unknown command alone is shown in red and does not count as an error
    expect(
        text.locator('[style*="color:#cc0000"], [style*="color: rgb(204, 0, 0)"]')
    ).to_have_count(0)
    expect(text.locator("p").last).to_contain_text("$5-$6")


def test_a_lost_connection_is_said(page: Page) -> None:
    ask(page, "page: broken")
    expect(page.locator(".a .failed")).to_contain_text("The connection was lost")
    expect(page.locator(".a .md")).to_contain_text("The mass is 12.4 kg")
    ask(page, "busy")
    expect(page.locator(".a .failed").last).to_contain_text("still being written")
    expect(page.locator("#ask")).to_have_value("busy")


def test_stopping(page: Page, services: Services) -> None:
    ask(page, "slow")
    arrived(page, services)
    page.click("#go >> text=Stop")
    expect(page.locator(".a")).to_contain_text("Stopped.")
    assert services.left.wait(5)
    expect(page.locator("#go")).to_have_text("Ask")


def test_conversations(page: Page, services: Services) -> None:
    services.chats = [{"id": "conv_1", "metadata": {"title": "<b>Masses</b>"}}]
    said = {"type": "output_text", "text": "Yes.", "annotations": []}
    services.items = [
        {"role": "user", "content": [{"type": "input_text", "text": "Is it heavy?"}]},
        {"type": "message", "role": "assistant", "content": [said]},
    ]
    page.reload()
    entry = page.locator("#list li")
    expect(entry.locator("button").first).to_have_text("<b>Masses</b>")
    entry.locator("button").first.click()
    expect(page.locator(".q")).to_have_text("Is it heavy?")
    expect(page.locator(".a .md")).to_have_text("Yes.")
    entry.hover()
    page.click("[aria-label^=Delete]")
    page.click("dialog >> text=Cancel")
    assert not [c for c in services.calls if c[0] == "DELETE"]
    page.click("[aria-label^=Delete]")
    page.click("#dialog-ok")
    expect(page.locator("#list li")).to_have_count(0)
    assert ("DELETE", "/v1/conversations/conv_1", None) in services.calls


def test_on_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    page.reload()
    expect(page.locator(".eg h2")).to_be_visible()
    ask(page)
    page.click(".a .c")
    expect(page.locator(".side .doc .lit")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    page.keyboard.press("Escape")
    page.click("#menu")
    expect(page.locator("#nav")).to_be_visible()


def test_folders_and_papers(page: Page, services: Services) -> None:
    page.click("#to-papers")
    folders = page.locator("#nav .folders")
    expect(folders.locator("a")).to_have_text(["All papers64", "papers63", "wiki1"])
    expect(page.locator(".docs li")).to_have_count(50)
    folders.get_by_role("link", name="papers 63").click()
    expect(folders.locator("a")).to_have_text(
        ["All papers64", "papers63", "gadgets60", "widgets3", "wiki1"]
    )
    page.locator(".inner a", has_text="widgets").click()
    expect(page.locator(".path")).to_have_text("All papers \u203a papers \u203a widgets")
    expect(page.locator(".docs li")).to_have_count(3)
    first = page.locator(".docs li").first
    expect(first).to_contain_text("<b>Short</b>")  # text of the document stays text
    expect(first).to_contain_text("1991")
    expect(first.locator(".katex")).to_have_count(1)
    page.click(".path >> text=papers >> nth=1")
    expect(page.locator(".docs li")).to_have_count(50)
    page.click("text=Show more")
    expect(page.locator(".docs li")).to_have_count(63)
    page.go_back()
    expect(page.locator(".path h2")).to_have_text("widgets")


def test_filters_are_in_the_address(page: Page, services: Services) -> None:
    page.click("#to-papers")
    page.fill(".filters >> text=Words in the title", "paper 2 ")
    expect(page.locator(".docs li")).to_have_count(12)  # 2 in both, 20 to 29 in one
    page.fill(".filters >> text=Year from", "1990")
    page.select_option(".filters >> text=Kind", "note")
    page.select_option(".filters >> text=Order", "-year")
    expect(page.locator(".active button")).to_have_count(3)
    page.wait_for_function("() => location.hash.includes('sort=-year')")
    page.wait_for_timeout(200)
    asked = [c[2] for c in services.calls if c[1] == "/v1/documents:list"][-1]
    wanted = {"title": "paper 2", "year": {"from": 1990}, "kind": "note"}
    assert (asked["filters"], asked["sort"]) == (wanted, "-year")
    page.reload()
    expect(page.locator(".active button")).to_have_count(3)
    page.click("[aria-label='Remove filter Title: paper 2']")
    expect(page.locator(".active button")).to_have_count(2)
    expect(page.locator(".filters >> text=Words in the title")).to_have_value("")
    page.goto(page.url.split("#")[0] + "#/papers/wiki")
    expect(page.locator(".filters label")).to_have_count(2)  # its documents have only a title


def test_opening_papers(page: Page) -> None:
    page.click("#to-papers")
    page.click("#nav .folders >> text=papers")
    page.click(".docs a >> nth=1")
    panel = page.locator("main .side:visible")
    expect(page.locator("#nav")).to_be_hidden()
    expect(panel.locator("h2")).to_have_text("The record of d2")
    at_page(panel.locator(".page"), 1)
    expect(panel.locator(".doc")).to_contain_text("This is page 1.")
    expect(panel.locator(".lit")).to_have_count(0)
    expect(panel.locator(".tab-pdf")).to_be_enabled()
    original = panel.locator(".original")
    expect(original).to_have_attribute("href", "https://papers.example.org/pdf/d2#page=1")
    page.click("#menu")
    page.click("#nav .folders >> text=wiki")
    page.click(".docs a")
    expect(panel.locator(".page")).to_have_text("Whole text")
    expect(panel.locator(".doc")).to_contain_text("All of it.")
    expect(page.locator("#opened li")).to_have_count(2)


def test_scrolling_through_the_pages(page: Page, services: Services) -> None:
    """Pages load when they come near, and what is read does not move when those above do."""
    page.goto(page.url.split("#")[0] + "#/paper/papers/long?page=30")
    panel = page.locator("main .side:visible")
    doc, field = panel.locator(".doc"), panel.locator(".page input")

    def sheet(n: int) -> Locator:
        return panel.locator(f".sheet[data-page='{n}']")

    def at_the_top(n: int) -> None:
        """Also after the pages above it got their height, which takes a moment."""
        page.wait_for_function(
            """(n) => {
                const sheet = document.querySelector(`.side:not([hidden]) [data-page="${n}"]`);
                const top = sheet.closest(".doc").getBoundingClientRect().top;
                return Math.abs(sheet.getBoundingClientRect().top - top) < 3;
            }""",
            arg=n,
        )

    at_page(panel.locator(".page"), 30, 60)
    expect(sheet(29)).to_contain_text("This is page 29.")  # above it, without being asked for
    expect(sheet(31)).to_contain_text("This is page 31.")
    at_the_top(30)
    asked = {c[1] for c in services.calls if "/documents/long" in c[1]}
    assert asked
    expect(sheet(45)).to_have_text("")  # far away

    doc.hover()
    page.mouse.wheel(0, 3000)
    expect(field).not_to_have_value("30")
    page.wait_for_function("() => /page=3[1-9]$/.test(location.hash)")
    now = int(field.input_value())
    expect(sheet(now)).to_contain_text(f"This is page {now}.")

    field.fill("50")
    field.press("Enter")
    at_page(panel.locator(".page"), 50, 60)
    expect(sheet(50)).to_contain_text("This is page 50.")
    expect(sheet(49)).to_contain_text("This is page 49.")
    at_the_top(50)
    page.wait_for_function("() => location.hash.endsWith('page=50')")

    for typed, shown in (("999", 60), ("0", 60), ("", 60), ("1", 1)):
        field.fill(typed)
        field.press("Enter")
        at_page(panel.locator(".page"), shown, 60)
    expect(panel.locator(".back")).to_be_disabled()
    field.fill("7")
    field.press("Escape")
    at_page(panel.locator(".page"), 1, 60)

    doc.focus()
    page.keyboard.press("End")
    at_page(panel.locator(".page"), 60, 60)

    field.fill("20")
    field.press("Enter")
    expect(sheet(20)).to_contain_text("This is page 20.")
    page.click("#to-chat")
    page.go_back()  # the place is kept while another tab is shown
    at_page(panel.locator(".page"), 20, 60)
    at_the_top(20)


def test_contents_and_abstract(page: Page) -> None:
    site = page.url.split("#")[0]
    page.goto(f"{site}#/paper/papers/long")
    panel = page.locator("main .side:visible")
    number, contents = panel.locator(".page"), panel.locator("nav.contents")
    at_page(number, 1, 60)
    expect(contents).to_have_count(0)  # closed at first
    panel.locator(".to-contents").click()
    expect(contents.locator("li")).to_have_text(
        ["Abstract2", re.compile("^Results"), "Mass37", "End59"]
    )
    expect(contents.locator(".katex")).to_have_count(1)

    def at_the_top(text: str) -> None:
        page.wait_for_function(
            """(text) => {
                const doc = document.querySelector(".side:not([hidden]) .doc");
                const part = [...doc.querySelectorAll("p")].find((p) => p.textContent === text);
                if (!part) return false;
                const top = doc.getBoundingClientRect().top;
                return Math.abs(part.getBoundingClientRect().top - top) < 3;
            }""",
            arg=text,
        )

    contents.locator("text=Mass").click()
    at_page(number, 37, 60)
    at_the_top("Line 20.")
    panel.locator(".to-abstract").click()
    at_page(number, 2, 60)
    at_the_top("This is page 2.")
    contents.locator("text=Mass").click()  # on a page that is loaded already
    at_the_top("Line 20.")
    page.keyboard.press("Escape")
    expect(contents).to_have_count(0)

    page.goto(f"{site}#/paper/papers/d2")  # no list, and the abstract only in the catalogue
    expect(panel.locator("h2")).to_have_text("The record of d2")
    expect(panel.locator(".to-contents")).to_have_count(0)
    panel.locator(".to-abstract").click()
    expect(contents).to_contain_text("and <b>more</b>.")
    expect(contents.locator(".katex")).to_have_count(1)
    expect(contents).to_contain_text("From the catalogue")

    page.goto(f"{site}#/paper/wiki/d1")  # without pages
    panel.locator(".to-contents").click()
    expect(contents.locator("li")).to_have_count(3)

    page.set_viewport_size({"width": 390, "height": 780})
    page.goto(f"{site}#/paper/papers/long")
    panel.locator(".to-contents").click()  # there over the text
    contents.locator("text=End").click()
    expect(contents).to_have_count(0)
    at_page(number, 59, 60)


def test_scrolling_through_a_pdf(browser: Browser, chat: str) -> None:
    page = browser.new_page(viewport={"width": 1000, "height": 700})
    page.set_default_timeout(10_000)
    page.route(
        "https://papers.example.org/pdf/long",
        lambda route: route.fulfill(
            body=pdf_of_pages(60),
            content_type="application/pdf",
            headers={"access-control-allow-origin": "*"},
        ),
    )
    page.goto(f"{chat}/?key={KEY}")
    expect(page.locator(".eg h2")).to_be_visible()
    page.goto(f"{chat}/#/paper/papers/long?page=30")
    at_page(page.locator(".side .page"), 30, 60)
    page.click(".side .tab-pdf")  # the other view begins at the same page
    for n in (30, 29):
        expect(page.locator(f".sheet[data-page='{n}'] canvas")).to_be_visible()
    at_page(page.locator(".side .page"), 30, 60)
    for n in range(32, 60, 3):
        page.locator(".page input").fill(str(n))
        page.keyboard.press("Enter")
        expect(page.locator(f".sheet[data-page='{n}'] canvas")).to_be_visible()
    assert page.locator(".side canvas").count() <= 15  # drawn pages need much memory
    page.locator(".page input").fill("30")
    page.keyboard.press("Enter")
    expect(page.locator(".sheet[data-page='30'] canvas")).to_be_visible()
    page.click(".side .tab-text")
    expect(page.locator(".sheet[data-page='30']")).to_contain_text("This is page 30.")
    at_page(page.locator(".side .page"), 30, 60)
    page.close()


def test_papers_in_tabs(page: Page) -> None:
    tabs, panel = page.locator("#opened li"), page.locator("main .side:visible")
    ask(page)
    page.click(".a .c")  # a source opens in a tab at once
    expect(tabs).to_have_count(1)
    expect(page.locator("aside.side")).to_have_count(0)
    at_page(panel.locator(".page"), 3)
    panel.locator(".forward").click()
    at_page(panel.locator(".page"), 4)
    page.go_back()
    expect(page.locator("#talk")).to_be_visible()
    page.click(".a .c")  # the same tab, at the cited passage again
    at_page(panel.locator(".page"), 3)
    expect(panel.locator(".lit")).to_be_visible()
    expect(tabs).to_have_count(1)

    page.click("#to-papers")
    page.click("#nav .folders >> text=papers")
    for nth in (1, 2, 1):  # the last is open already
        page.click(f".docs a >> nth={nth}")
        at_page(panel.locator(".page"), 1)
        page.click("#to-papers")
    expect(tabs).to_have_count(3)
    tabs.nth(1).locator("a").click()
    panel.locator(".forward").click()
    at_page(panel.locator(".page"), 2)
    expect(panel.locator(".doc")).to_contain_text("This is page 2.")
    tabs.nth(2).locator("a").click()
    at_page(panel.locator(".page"), 1)
    page.go_back()
    at_page(panel.locator(".page"), 2)
    assert page.url.endswith("?page=2")

    page.reload()
    expect(tabs).to_have_count(3)
    at_page(panel.locator(".page"), 2)
    expect(tabs.nth(2)).to_contain_text(
        "The record of"
    )  # the title, also where it was not shown yet
    kept = page.evaluate("JSON.stringify(sessionStorage)")
    assert "#/paper/" in kept
    assert "record" not in kept

    # to the next, then the one before, then where one was
    tabs.nth(1).get_by_label("Close").click()
    expect(tabs).to_have_count(2)
    expect(tabs.nth(1)).to_have_class("on")
    tabs.nth(0).locator("a").click(button="middle")
    expect(tabs).to_have_count(1)
    page.click("#to-papers")
    tabs.locator("a").click()
    tabs.get_by_label("Close").click()
    expect(tabs).to_have_count(0)
    expect(page.locator("#papers")).to_be_visible()
    refused = {"error": "not_found", "message": "There is no such document."}
    page.route("**/chat/documents/papers/secret/x", lambda r: r.fulfill(status=404, json=refused))
    page.goto(page.url.split("#")[0] + "#/paper/papers/secret/x")
    expect(page.locator("main .doc .failed")).to_be_visible()
    expect(tabs).to_have_text(["x\u2715"])


def test_a_tab_in_its_own_window(page: Page) -> None:
    ask(page)
    page.click(".a .c")
    page.click(".side .forward")
    at_page(page.locator(".side .page"), 4)
    with page.context.expect_page() as opened:
        page.locator("#opened .detach").click()
    window = opened.value
    at_page(window.locator(".side:visible .page"), 4)
    expect(window.locator("#opened li")).to_have_count(1)
    assert window.evaluate("window.opener") is None
    expect(page.locator("#opened li")).to_have_count(0)  # moved, and the answer is there again
    expect(page.locator(".a .c")).to_be_visible()


def test_a_source_without_an_address_opens_beside(page: Page, services: Services) -> None:
    services.text = "The mass is set in the code [s6]."
    ask(page)
    page.click(".a .c")
    expect(page.locator("aside.side")).to_be_visible()
    expect(page.locator(".a .c")).to_be_visible()
    expect(page.locator("#opened li")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.locator("aside.side")).to_have_count(0)


def test_tabs_keep_their_place(page: Page, services: Services) -> None:
    ask(page)
    page.click(".a .c")
    page.click(".side .forward")
    at_page(page.locator(".side .page"), 4)
    page.click("#to-chat")
    ask(page, "slow")
    arrived(page, services)
    expect(page.locator("#go")).to_have_text("Stop")
    page.fill("#ask", "next")
    page.click("#to-papers")
    page.click("#nav .folders >> text=wiki")
    expect(page.locator(".side:visible")).to_have_count(0)
    page.click("#opened a")
    at_page(page.locator(".side:visible .page"), 4)
    page.click("#to-chat")
    expect(page.locator("#ask")).to_have_value("next")
    expect(page.locator("#go")).to_have_text("Stop")
    assert not services.left.is_set()  # the answer is still being written
    page.click("#to-papers")
    expect(page.locator(".path h2")).to_have_text("wiki")
    page.click("#to-chat")
    page.click("#go")
    assert services.left.wait(5)


def test_papers_on_a_phone(page: Page) -> None:
    page.set_viewport_size({"width": 360, "height": 740})
    page.reload()
    page.click("#to-papers")
    page.click(".inner >> text=papers")
    page.click(".inner >> text=widgets")
    expect(page.locator(".docs li")).to_have_count(3)
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    page.click("#menu")
    page.click("#nav .folders >> text=wiki")
    expect(page.locator("#nav")).to_be_hidden()
    page.click(".docs a")
    expect(page.locator(".side:visible .doc")).to_contain_text("All of it.")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360


def test_commands(page: Page, services: Services) -> None:
    box, offers = page.locator("#ask"), page.locator("#commands li")
    box.fill("/")
    expect(offers).to_have_count(3)  # no /tokens in test mode, no topics
    page.keyboard.press("Escape")
    expect(offers).to_have_count(0)
    box.fill("/PAP")
    expect(offers).to_have_count(1)
    page.keyboard.press("Tab")
    expect(box).to_have_value("/papers ")
    page.keyboard.type("paper 2")
    page.keyboard.press("Enter")
    expect(page.locator(".active button")).to_have_text("Title: paper 2 \u2715")
    page.click("#to-chat")
    expect(box).to_have_value("")
    box.fill("/graph")
    page.keyboard.press("Enter")
    expect(page.locator("#toast")).to_contain_text("no command \u201c/graph\u201d")
    expect(box).to_have_value("/graph")
    box.fill("/help")
    page.keyboard.press("Enter")
    expect(offers).to_have_count(3)
    page.keyboard.press("ArrowDown")
    expect(page.locator("[aria-selected=true][role=option]")).to_contain_text("/new")
    assert not [c for c in services.calls if c[1] == "/v1/responses"]
    ask(page, "slow")
    arrived(page, services)
    expect(page.locator("#go")).to_have_text("Stop")
    ask(page, "/new")  # also while an answer is being written
    expect(page.locator(".eg h2")).to_be_visible()
    assert services.left.wait(5)
    ask(page, " /afs/x is a path")
    expect(page.locator(".q")).to_have_text("/afs/x is a path")


def test_name_and_logo_of_an_instance(browser: Browser, services: Services, tmp_path: Path) -> None:
    logo = tmp_path / "logo.svg"
    logo.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"/>')
    brand = {"title": "WIDGETS", "subtitle": "Maps for <b>all</b>", "logo": logo, "icon": logo}
    brand["color"] = "#307bbf"
    config = Config.model_validate({**configuration(services.url).model_dump(), "page": brand})
    with serve(create_app(config, TestMode("t", KEY))) as url:
        page = browser.new_page(viewport={"width": 1300, "height": 800})
        page.goto(f"{url}/?key={KEY}")
        expect(page).to_have_title("WIDGETS")
        expect(page.locator("#subtitle")).to_have_text("Maps for <b>all</b>")
        expect(page.locator("#logo")).to_be_visible()
        page.wait_for_function("() => document.getElementById('logo').naturalWidth === 40")
        side = "getComputedStyle(document.getElementById('nav')).backgroundColor"
        assert page.evaluate(side) == "rgb(39, 100, 155)"
        icon = page.request.get(f"{url}/static/brand/icon")
        assert (icon.headers["content-type"], icon.text()) == ("image/svg+xml", logo.read_text())
        assert str(tmp_path) not in page.request.get(f"{url}/chat/session").text()
        expect(page.locator(".eg .name")).to_be_hidden()
        page.set_viewport_size({"width": 360, "height": 740})
        expect(page.locator(".eg .name")).to_have_text("WIDGETS \u2013 Maps for <b>all</b>")
        page.close()


def test_a_pdf_shows_its_pictures(browser: Browser, chat: str, services: Services) -> None:
    """Scans and bitmap fonts need decoders that PDF.js loads separately."""
    page = browser.new_page()
    page.set_default_timeout(10_000)
    page.route(
        SCAN,
        lambda route: route.fulfill(
            body=pdf_of_pictures(),
            content_type="application/pdf",
            headers={"access-control-allow-origin": "*"},
        ),
    )
    page.goto(f"{chat}/?key={KEY}")
    expect(page.locator(".eg h2")).to_be_visible()
    services.text = "It was scanned [s3]."
    ask(page)
    page.click(".a .c")
    page.click(".side .tab-pdf")
    expect(page.locator(".side .doc canvas")).to_be_visible()
    dark = page.locator(".side .doc canvas").evaluate(
        """(canvas) => [0.25, 0.75].map((x) => {
            const at = [canvas.width * x, canvas.height / 2];
            return canvas.getContext("2d").getImageData(...at, 1, 1).data[0] < 50;
        })"""
    )
    assert dark == [True, True]
    page.close()
