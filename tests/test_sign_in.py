"""Sign-in against a stand-in for the sign-in service (docs/spec.md 4)."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlencode

import httpx2
import pytest
from conftest import Services, configuration, serve
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from playwright.sync_api import Page, expect

from pg_retrieve_chat.app import COOKIE, LOGIN_COOKIE, create_app
from pg_retrieve_chat.config import Config

SECRET = "client-secret"


@dataclass
class Issuer:
    """Signs everybody in as Kim, without a form."""

    url: str = ""
    seconds: int = 1200
    wrong: dict[str, Any] = field(default_factory=dict)
    renewable: bool = True
    codes: dict[str, dict[str, str]] = field(default_factory=dict)
    refresh: str = ""
    count: int = 0
    revoked: list[str] = field(default_factory=list)

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/.well-known/openid-configuration")
        def discovery() -> dict[str, str]:
            return {
                "issuer": self.url,
                "authorization_endpoint": f"{self.url}/authorize",
                "token_endpoint": f"{self.url}/token",
                "revocation_endpoint": f"{self.url}/revoke",
                "end_session_endpoint": f"{self.url}/logout",
            }

        @app.get("/authorize")
        def authorize(request: Request) -> Response:
            asked = dict(request.query_params)
            assert (asked["client_id"], asked["response_type"]) == ("chat", "code")
            assert asked["code_challenge_method"] == "S256"
            code = f"code-{len(self.codes)}"
            self.codes[code] = asked
            back = urlencode({"code": code, "state": asked["state"]})
            return RedirectResponse(f"{asked['redirect_uri']}?{back}", 303)

        @app.post("/token")
        async def token(request: Request) -> Response:
            form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
            assert (form["client_id"], form["client_secret"]) == ("chat", SECRET)
            if form["grant_type"] == "refresh_token":
                if not self.renewable or form["refresh_token"] != self.refresh:
                    return JSONResponse({"error": "invalid_grant"}, 400)
                return JSONResponse(self.tokens())
            asked = self.codes.pop(form["code"], None)
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if not asked or asked["code_challenge"] != challenge:
                return JSONResponse({"error": "invalid_grant"}, 400)
            claims = {
                "iss": self.url, "aud": "chat", "azp": "chat", "nonce": asked["nonce"],
                "exp": time.time() + 600, "name": "Kim <b>Example</b>", **self.wrong,
            }  # fmt: skip
            part = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
            return JSONResponse({**self.tokens(), "id_token": f"e30.{part}.x"})

        @app.post("/revoke")
        async def revoke(request: Request) -> dict[str, str]:
            self.revoked.append(parse_qs((await request.body()).decode())["token"][0])
            return {}

        @app.get("/logout")
        def logout(post_logout_redirect_uri: str) -> Response:
            return RedirectResponse(post_logout_redirect_uri, 303)

        return app

    def tokens(self) -> dict[str, Any]:
        """A refresh token is good for one use, as at a strict service."""
        self.count += 1
        self.refresh = f"refresh-{self.count}"
        return {
            "access_token": f"access-{self.count}",
            "refresh_token": self.refresh,
            "expires_in": self.seconds,
        }


@pytest.fixture
def issuer() -> Iterator[Issuer]:
    fake = Issuer()
    with serve(fake.app()) as url:
        fake.url = url
        yield fake


@pytest.fixture
def app(services: Services, issuer: Issuer) -> FastAPI:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = configuration(services.url).model_dump()
    config["server"] = {"port": port, "public_url": f"http://localhost:{port}"}
    config["sign_in"] = {"issuer": issuer.url, "client_id": "chat", "name": "Example Login"}
    app = create_app(Config.model_validate(config), SECRET)
    app.state.port = port
    return app


@pytest.fixture
def signed(app: FastAPI) -> Iterator[str]:
    with serve(app, app.state.port):
        yield f"http://localhost:{app.state.port}"


class Browser:
    """Keeps cookies by hand: Python's cookie jar holds `Secure` ones back on http."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.cookies: dict[str, str] = {}
        self.http = httpx2.Client(base_url=base, headers={"origin": base})

    def call(self, method: str, path: str, **more: Any) -> httpx2.Response:
        self.http.cookies.clear()
        cookie = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        answer = self.http.request(method, path, headers={"cookie": cookie}, **more)
        for line in answer.headers.get_list("set-cookie"):
            name, _, rest = line.partition("=")
            assert "HttpOnly" in line
            assert "Secure" in line
            assert "Path=/" in line
            assert "samesite=lax" in line.lower()
            assert "domain" not in line.lower()
            value = rest.split(";")[0].strip('"')
            self.cookies[name] = value
            if not value:
                del self.cookies[name]
        return answer

    def to_service(self) -> str:
        """Start a sign-in; the address with which the service sends the browser back."""
        there = self.call("GET", "/auth/login").headers["location"]
        back = httpx2.get(there).headers["location"]
        return back.removeprefix(self.base)

    def sign_in(self) -> httpx2.Response:
        return self.call("GET", self.to_service())


@pytest.fixture
def browser_a(signed: str) -> Browser:
    return Browser(signed)


def test_signing_in(browser_a: Browser, services: Services) -> None:
    first = browser_a.call("GET", "/")
    assert (first.status_code, first.headers["location"]) == (303, "/auth/login")
    done = browser_a.sign_in()
    assert (done.status_code, done.headers["location"]) == (303, "/")
    assert set(browser_a.cookies) == {COOKIE}
    assert browser_a.call("GET", "/").status_code == 200
    session = browser_a.call("GET", "/chat/session")
    assert session.json()["name"] == "Kim <b>Example</b>"
    assert (session.json()["test_mode"], session.json()["can_read"]) == (False, True)
    seen = str(browser_a.cookies) + session.text + str(session.headers) + str(done.headers)
    assert "access-" not in seen
    assert "refresh-" not in seen
    assert SECRET not in seen
    assert services.tokens == {"Bearer access-1"}


def test_nothing_without_a_session(browser_a: Browser, services: Services) -> None:
    browser_a.cookies[COOKIE] = "guessed"
    for path in ("/chat/session", "/chat/conversations", "/chat/documents/papers/widgets/a?page=1"):
        answer = browser_a.call("GET", path)
        assert (answer.status_code, answer.json()["error"]["code"]) == (401, "signed_out")
    asked = browser_a.call("POST", "/chat/responses", json={"model": "w", "input": "x"})
    assert asked.status_code == 401
    assert services.calls == []


def test_an_answer_for_another_browser_is_refused(browser_a: Browser, app: FastAPI) -> None:
    foreign = browser_a.to_service()  # an attacker's sign-in, sent to somebody else
    victim = Browser(browser_a.base)
    assert victim.call("GET", foreign).status_code == 400
    victim.call("GET", "/auth/login")
    assert victim.call("GET", foreign).status_code == 400
    assert COOKIE not in victim.cookies
    assert app.state.sign_in.sessions == {}


def test_an_answer_works_once(browser_a: Browser) -> None:
    back = browser_a.to_service()
    state = browser_a.cookies[LOGIN_COOKIE]
    assert browser_a.call("GET", back).status_code == 303
    browser_a.cookies = {LOGIN_COOKIE: state}
    assert browser_a.call("GET", back).status_code == 400


@pytest.mark.parametrize(
    "wrong",
    [
        {"iss": "https://other.example.org"},
        {"aud": "other"},
        {"azp": "other"},
        {"nonce": "old"},
        {"exp": 1},
        {"aud": None},
    ],
)
def test_a_wrong_id_token_is_refused(
    browser_a: Browser, issuer: Issuer, wrong: dict[str, Any]
) -> None:
    issuer.wrong = wrong
    assert browser_a.sign_in().status_code == 400
    assert COOKIE not in browser_a.cookies


def test_a_refusal_is_said_without_its_text(browser_a: Browser) -> None:
    browser_a.call("GET", "/auth/login")
    state = browser_a.cookies[LOGIN_COOKIE]
    query = {"state": state, "error": "access_denied", "error_description": "<script>x</script>"}
    answer = browser_a.call("GET", "/auth/callback", params=query)
    assert answer.status_code == 400
    assert "refused" in answer.text
    assert "script" not in answer.text


def test_a_turn_gets_a_token_that_lasts(
    browser_a: Browser, issuer: Issuer, services: Services
) -> None:
    issuer.seconds = 200  # enough for a list, not for an answer of up to 300 seconds
    browser_a.sign_in()
    browser_a.call("GET", "/chat/conversations")
    assert services.tokens == {"Bearer access-1"}
    issuer.seconds = 1200
    ask = {"model": "w", "input": "x"}
    assert browser_a.call("POST", "/chat/responses", json=ask).status_code == 200
    assert services.tokens == {"Bearer access-1", "Bearer access-2"}


def test_calls_at_once_renew_once(browser_a: Browser, issuer: Issuer) -> None:
    from concurrent.futures import ThreadPoolExecutor

    issuer.seconds = 1
    browser_a.sign_in()
    issuer.seconds = 1200
    cookie = {"cookie": f"{COOKIE}={browser_a.cookies[COOKIE]}"}
    address = f"{browser_a.base}/chat/conversations"
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: httpx2.get(address, headers=cookie).status_code, range(6)))
    assert codes == [200] * 6
    assert issuer.count == 2


def test_a_session_ends(browser_a: Browser, issuer: Issuer, app: FastAPI) -> None:
    now = [time.time()]
    issuer.wrong = {"exp": now[0] + 1e6}  # the clock below runs ahead of the service
    browser_a.sign_in()
    app.state.sign_in.clock = lambda: now[0]
    now[0] += 119 * 60
    assert browser_a.call("GET", "/chat/session").status_code == 200
    now[0] += 121 * 60  # not used for two hours
    assert browser_a.call("GET", "/chat/session").status_code == 401

    browser_a.sign_in()
    for _ in range(9):
        now[0] += 3600
        assert browser_a.call("GET", "/chat/session").status_code == 200
    now[0] += 3601  # used all the time, but ten hours old
    assert browser_a.call("GET", "/chat/session").status_code == 401

    browser_a.sign_in()
    now[0] += 1200
    issuer.renewable = False  # for example an account that was closed
    assert browser_a.call("GET", "/chat/session").status_code == 401
    assert app.state.sign_in.sessions == {}


def test_a_service_that_is_down_does_not_end_the_session(browser_a: Browser, app: FastAPI) -> None:
    browser_a.sign_in()
    session = next(iter(app.state.sign_in.sessions.values()))
    session.expires = 0
    service = app.state.sign_in._service
    good = service["token_endpoint"]
    service["token_endpoint"] = "http://127.0.0.1:9/token"
    answer = browser_a.call("GET", "/chat/conversations")
    assert (answer.status_code, answer.json()["error"]["code"]) == (502, "unavailable")
    service["token_endpoint"] = good
    assert browser_a.call("GET", "/chat/conversations").status_code == 200


def test_signing_out(browser_a: Browser, issuer: Issuer) -> None:
    browser_a.sign_in()
    before = dict(browser_a.cookies)
    foreign = httpx2.post(
        f"{browser_a.base}/auth/logout",
        headers={"origin": "https://evil.example.org", "cookie": f"{COOKIE}={before[COOKIE]}"},
    )
    assert foreign.status_code == 403
    address = browser_a.call("POST", "/auth/logout").json()["address"]
    assert address == "/auth/signed-out"  # still signed in at the service
    assert issuer.revoked == ["refresh-1"]
    assert browser_a.cookies == {}
    browser_a.cookies = before  # a copy of the cookie is worth nothing now
    assert browser_a.call("GET", "/chat/session").status_code == 401


def test_personal_tokens(browser_a: Browser, services: Services) -> None:
    assert browser_a.call("GET", "/chat/tokens").status_code == 401
    browser_a.sign_in()
    listed = browser_a.call("GET", "/chat/tokens")
    assert listed.headers["cache-control"] == "no-store"
    found = listed.json()["tokens"]
    assert [(t["label"], t["read_only"]) for t in found] == [
        ("Laptop", True), ("From the <b>CLI</b>", False),
    ]  # fmt: skip
    made = browser_a.call("POST", "/chat/tokens", json={"label": "Notebook", "days": 30})
    assert (made.status_code, made.json()["token"]) == (201, "pgr_new-secret")
    assert made.headers["cache-control"] == "no-store"
    wanted = {"label": "Notebook", "expires_in_days": 30, "role_ceiling": "read"}
    assert services.calls[-1] == ("POST", "/v1/me/tokens", wanted)
    more = {"label": "x", "days": 30, "role_ceiling": "admin"}
    assert browser_a.call("POST", "/chat/tokens", json=more).status_code == 422
    long = browser_a.call("POST", "/chat/tokens", json={"label": "x", "days": 365})
    assert (long.status_code, "180 days" in long.json()["error"]["message"]) == (422, True)
    assert browser_a.call("DELETE", "/chat/tokens/1").status_code == 204
    assert services.calls[-1][:2] == ("DELETE", "/v1/me/tokens/1")


def test_waiting_sign_ins_are_limited(browser_a: Browser, app: FastAPI) -> None:
    from pg_retrieve_chat import access

    browser_a.call("GET", "/auth/login")
    waiting = app.state.sign_in.pending
    some = next(iter(waiting.values()))
    waiting.update({f"s{i}": some for i in range(access.MAX_PENDING + 5)})
    browser_a.call("GET", "/auth/login")
    assert len(app.state.sign_in.pending) == access.MAX_PENDING


# in a browser ------------------------------------------------------------------------


@pytest.fixture
def signed_page(browser: Any, signed: str) -> Iterator[Page]:
    context = browser.new_context(viewport={"width": 1300, "height": 800})
    page = context.new_page()
    page.set_default_timeout(5000)
    wrong: list[str] = []
    page.on("pageerror", lambda e: wrong.append(str(e)))
    page.goto(signed)
    yield page
    assert wrong == []
    context.close()


def test_the_page_after_signing_in_and_out(signed_page: Page, signed: str) -> None:
    expect(signed_page).to_have_url(f"{signed}/")
    expect(signed_page.locator("#user-name")).to_have_text("Kim <b>Example</b>")
    expect(signed_page.locator("#test")).to_be_hidden()
    signed_page.click("#sign-out")
    expect(signed_page.locator("h1")).to_have_text("You are signed out")
    expect(signed_page).to_have_url(f"{signed}/auth/signed-out")  # not at the service
    signed_page.click("text=Sign in again")
    expect(signed_page.locator("#user-name")).to_be_visible()

    signed_page.click("#sign-out")
    with signed_page.expect_request("**/logout?*") as left:
        signed_page.click("text=Also sign out of Example Login")
    assert "post_logout_redirect_uri=" in left.value.url
    expect(signed_page.locator("main")).to_contain_text("Also at Example Login.")
    expect(signed_page.locator("a")).to_have_count(1)
    signed_page.reload()
    expect(signed_page.locator("a")).to_have_count(2)


def test_a_question_survives_a_new_sign_in(signed_page: Page, app: FastAPI) -> None:
    expect(signed_page.locator(".eg h2")).to_be_visible()
    app.state.sign_in.sessions.clear()  # as after a restart
    signed_page.fill("#ask", "page: how heavy is it?")
    signed_page.keyboard.press("Enter")
    expect(signed_page.locator("dialog")).to_contain_text("Your sign-in has ended")
    signed_page.click("#dialog-ok")
    expect(signed_page.locator("#user-name")).to_be_visible()
    expect(signed_page.locator("#ask")).to_have_value("page: how heavy is it?")


def test_tokens_in_the_page(signed_page: Page, services: Services) -> None:
    page = signed_page
    page.fill("#ask", "/tokens")
    page.keyboard.press("Enter")
    entries = page.locator("#tokens li")
    expect(entries).to_have_count(2)
    expect(entries.last).to_contain_text("From the <b>CLI</b>")
    expect(entries.last).to_contain_text("not limited to reading")
    expect(page.locator("#token-days")).to_have_value("90")
    page.fill("#token-name", "Notebook")
    page.select_option("#token-days", "365")
    page.click("#token-create")
    expect(page.locator("#tokens .said")).to_have_text("expiry must be between 1 and 180 days")
    page.select_option("#token-days", "180")
    page.click("#token-create")
    expect(page.locator("#new-token")).to_have_value("pgr_new-secret")
    expect(entries).to_have_count(3)
    page.click("[aria-label='Revoke Laptop']")
    expect(page.locator("#dialog")).to_contain_text("Laptop")
    page.keyboard.press("Escape")  # closes only the question
    expect(page.locator("#new-token")).to_be_visible()
    page.click("[aria-label='Revoke Laptop']")
    page.click("#dialog-ok")
    expect(entries).to_have_count(2)
    stored = "JSON.stringify([{...localStorage}, {...sessionStorage}, location.href])"
    assert "pgr_" not in page.evaluate(stored)
    page.click("#tokens [aria-label=Close]")
    page.click("#to-tokens")
    expect(entries).to_have_count(2)
    expect(page.locator("#new-token")).to_have_count(0)


def test_a_user_without_documents_is_told(
    signed_page: Page, signed: str, services: Services
) -> None:
    services.collections = []
    signed_page.goto(signed)
    expect(signed_page.locator("#log")).to_contain_text("no documents yet that you may read")
