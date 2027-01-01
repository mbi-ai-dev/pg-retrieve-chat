"""Asking for access, against a stand-in for GitLab and GitHub (docs/spec.md 3.4)."""

from __future__ import annotations

import socket
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import pytest
from conftest import Services, configuration, serve
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from playwright.sync_api import Browser as Chromium
from playwright.sync_api import expect
from pydantic import ValidationError
from test_sign_in import SECRET, Browser, Issuer, issuer  # noqa: F401

from pg_retrieve_chat import cli
from pg_retrieve_chat.app import create_app
from pg_retrieve_chat.config import Config, ConfigError
from pg_retrieve_chat.tracker import quoted

ASKED = {"institute": "Widget Lab", "reason": "For my thesis"}


@dataclass
class GitLab:
    kind: str = "gitlab"
    url: str = ""
    issues: list[dict[str, Any]] = field(default_factory=list)
    down: bool = False

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.api_route("/{path:path}", methods=["GET", "POST"])
        async def issues(request: Request, path: str) -> Any:
            if self.down:
                return JSONResponse({"message": "503"}, 503)
            if self.kind == "github":
                assert request.headers["authorization"] == "Bearer tracker-token"
                assert path == "repos/ops/requests/issues"
                if request.method == "GET":
                    assert request.query_params["state"] == "open"
                    return [i for i in self.issues if not i.get("closed")]
                new = {**await request.json(), "created_at": "2027-01-02T10:00:00Z"}
                self.issues.append(new)
                return JSONResponse(new, 201)
            assert request.headers["private-token"] == "tracker-token"
            assert request.scope["raw_path"] == b"/api/v4/projects/ops%2Frequests/issues"
            if request.method == "GET":
                assert request.query_params["state"] == "opened"
                label = request.query_params["labels"]
                return [i for i in self.issues if i["labels"] == label and not i.get("closed")]
            new = {**await request.json(), "created_at": "2027-01-02T10:00:00.000Z"}
            self.issues.append(new)
            return JSONResponse(new, 201)

        return app


@pytest.fixture
def gitlab(request: pytest.FixtureRequest) -> Iterator[GitLab]:
    fake = GitLab(kind="github" if request.function.__name__ == "test_github" else "gitlab")
    with serve(fake.app()) as url:
        fake.url = url
        yield fake


def settings(services: Services, issuer: Issuer, gitlab: GitLab, port: int) -> dict[str, Any]:  # noqa: F811
    return {
        **configuration(services.url).model_dump(),
        "server": {"port": port, "public_url": f"http://localhost:{port}"},
        "sign_in": {"issuer": issuer.url, "client_id": "chat"},
        "tracker": {"kind": gitlab.kind, "url": gitlab.url, "project": "ops/requests"},
        "access_requests": {"notice": "Two people read it.", "instructions": "Group: widgets"},
    }


@pytest.fixture
def site(services: Services, issuer: Issuer, gitlab: GitLab) -> Iterator[str]:  # noqa: F811
    services.collections = []
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = Config.model_validate(settings(services, issuer, gitlab, port))
    with serve(create_app(config, SECRET, "tracker-token"), port):
        yield f"http://localhost:{port}"


@pytest.fixture
def kim(site: str) -> Browser:
    browser = Browser(site)
    browser.sign_in()
    return browser


def test_one_open_request_per_person(kim: Browser, gitlab: GitLab) -> None:
    window = kim.call("GET", "/chat/session").json()
    assert window["can_read"] is False
    assert window["access"]["name"] == "Kim Example"
    assert window["access"]["email"] == "kim@example.org"
    assert window["access"]["since"] is None
    assert "instructions" not in window["access"]  # they are for the operators

    made = kim.call("POST", "/chat/access-request", json=ASKED)
    assert (made.status_code, made.json()) == (201, {"since": "2027-01-02T10:00:00.000Z"})
    (issue,) = gitlab.issues
    assert issue["title"] == "Access request: id:kim"
    assert (issue["labels"], issue["confidential"]) == ("access-request", True)
    for part in ("Kim Example", "kim@example.org", "Widget Lab", "For my thesis", "Group: widgets"):
        assert part in issue["description"]

    again = kim.call("POST", "/chat/access-request", json=ASKED)
    assert again.json() == made.json()
    assert len(gitlab.issues) == 1
    assert kim.call("GET", "/chat/session").json()["access"]["since"] == made.json()["since"]

    issue["closed"] = True
    assert kim.call("GET", "/chat/session").json()["access"]["since"] is None
    kim.call("POST", "/chat/access-request", json=ASKED)
    assert len(gitlab.issues) == 2


def test_github(kim: Browser, gitlab: GitLab, services: Services) -> None:
    gitlab.issues.append({"title": "Something else", "created_at": "2026-01-01T00:00:00Z"})
    for _ in range(2):
        made = kim.call("POST", "/chat/access-request", json={"reason": "@all\n/close"})
        assert (made.status_code, made.json()) == (201, {"since": "2027-01-02T10:00:00Z"})
    (_, issue) = gitlab.issues
    assert set(issue) == {"title", "body", "labels", "created_at"}
    assert issue["labels"] == ["access-request"]
    assert "@all\n/close\n```" in issue["body"]
    assert kim.call("GET", "/chat/session").json()["access"]["since"] == "2027-01-02T10:00:00Z"


def test_clicks_at_the_same_time_make_one_issue(
    kim: Browser, site: str, gitlab: GitLab, services: Services
) -> None:
    others = [Browser(site) for _ in range(4)]
    for other in others:
        other.cookies = dict(kim.cookies)
    with ThreadPoolExecutor(4) as pool:
        made = pool.map(lambda b: b.call("POST", "/chat/access-request", json=ASKED), others)
    assert {m.status_code for m in made} == {201}
    assert len(gitlab.issues) == 1


def test_who_may_ask(kim: Browser, site: str, services: Services, gitlab: GitLab) -> None:
    body = {"json": ASKED}
    assert Browser(site).call("POST", "/chat/access-request", **body).status_code == 401
    for bad in (
        {"reason": "  \n"},
        {"reason": "x" * 2001},
        {**ASKED, "email": "other@example.org"},
    ):
        assert kim.call("POST", "/chat/access-request", json=bad).status_code == 422
    kim.http.headers["origin"] = "https://evil.example.org"
    assert kim.call("POST", "/chat/access-request", **body).status_code == 403
    kim.http.headers["origin"] = site
    services.collections = [{"name": "wiki", "documents": 1, "fields": {}}]
    assert kim.call("POST", "/chat/access-request", **body).status_code == 409
    assert kim.call("GET", "/chat/session").json()["access"] is None
    assert gitlab.issues == []


def test_no_question_without_access(kim: Browser, services: Services) -> None:
    asked = {"model": "widgets", "input": "Is it heavy?"}
    refused = kim.call("POST", "/chat/responses", json=asked)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "no_access")
    assert not [c for c in services.calls if c[1] == "/v1/responses"]
    services.collections = [{"name": "wiki", "documents": 1, "fields": {}}]
    assert kim.call("POST", "/chat/responses", json=asked).status_code == 200


def test_a_tracker_that_is_down(kim: Browser, gitlab: GitLab) -> None:
    gitlab.down = True
    assert kim.call("GET", "/chat/session").json()["access"]["since"] is None
    failed = kim.call("POST", "/chat/access-request", json=ASKED)
    assert failed.status_code == 502
    assert gitlab.url not in failed.text


def test_text_of_users_stays_text(kim: Browser, gitlab: GitLab, services: Services) -> None:
    services.me["display_name"] = "Kim\n/close\u2028/assign"
    reason = "````\n/close\n@all ![x](https://evil.example.org/x.png)\u202e\x00"
    kim.call("POST", "/chat/access-request", json={"institute": "A\n/close", "reason": reason})
    text = gitlab.issues[0]["description"]
    _, block, after = text.split("`````")  # a fence longer than the one that was typed
    assert "Name:      Kim /close /assign\n" in block
    assert "Institute: A /close\n" in block
    assert "@all" in block
    assert "evil" not in after
    assert "\u202e" not in text
    assert "\x00" not in text
    assert quoted("a") == "```text\na\n```"


def test_the_window(chromium: Chromium, site: str, gitlab: GitLab) -> None:
    context = chromium.new_context(viewport={"width": 360, "height": 740})
    page = context.new_page()
    page.set_default_timeout(5000)
    wrong: list[str] = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.goto(site)
    expect(page.locator("#access")).to_contain_text("Kim Example (kim@example.org)")
    expect(page.locator("#access .notice")).to_contain_text("Two people read it.")
    expect(page.locator("#ask")).to_have_count(0)
    expect(page.locator("#request")).to_be_disabled()
    page.fill("#reason", "For my thesis")
    gitlab.down = True
    page.click("#request")
    expect(page.locator("#access .failed")).to_contain_text("does not answer")
    expect(page.locator("#reason")).to_have_value("For my thesis")
    gitlab.down = False
    page.click("#request")
    expect(page.locator("h1")).to_have_text("Your request was sent")
    page.reload()
    expect(page.locator("h1")).to_have_text("Your request was sent")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    page.click("#sign-out")
    expect(page.locator("h1")).to_have_text("You are signed out")
    assert wrong == []
    context.close()


@pytest.fixture
def chromium(browser: Chromium) -> Chromium:
    return browser


def test_configuration(
    services: Services,
    issuer: Issuer,  # noqa: F811
    gitlab: GitLab,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = settings(services, issuer, gitlab, 8080)
    for missing in ("tracker", "sign_in"):
        with pytest.raises(ValidationError, match="access_requests needs"):
            Config.model_validate({**good, missing: None})
    with pytest.raises(ValidationError, match="gitlab"):
        Config.model_validate({**good, "tracker": {**good["tracker"], "kind": "jira"}})
    monkeypatch.setattr(cli, "load_config", lambda: Config.model_validate(good))
    monkeypatch.setenv(cli.SECRET_VAR, "x")
    monkeypatch.delenv("PG_RETRIEVE_TOKEN", raising=False)
    monkeypatch.delenv(cli.TRACKER_VAR, raising=False)
    with pytest.raises(ConfigError, match=cli.TRACKER_VAR):
        cli._serve()
