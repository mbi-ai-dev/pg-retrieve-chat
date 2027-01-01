"""Who is asking (docs/spec.md 4): sign-in with OIDC, or the test mode.

Tokens stay in this process. The browser holds only the random id of its session.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx2

from pg_retrieve_chat.config import SignInConfig

log = logging.getLogger("pg_retrieve_chat.access")

LOGIN_SECONDS = 600
"""Time for the user to sign in."""
MAX_PENDING = 1000
MARGIN_S = 30


class SignInError(RuntimeError):
    """The sign-in did not succeed; the message is for the user."""


class SignedOutError(RuntimeError):
    """There is no session, or it has ended."""


@dataclass
class TestMode:
    """Everybody with the key acts with one core token."""

    __test__ = False
    token: str = field(repr=False)
    key: str = field(repr=False)


@dataclass
class Session:
    name: str
    access: str = field(repr=False)
    expires: float
    refresh: str | None = field(repr=False)
    created: float
    used: float
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)


@dataclass
class Pending:
    nonce: str = field(repr=False)
    verifier: str = field(repr=False)
    since: float


@dataclass
class SignIn:
    """Sign-ins at one service, and the sessions they opened."""

    config: SignInConfig
    public_url: str
    secret: str = field(repr=False)
    client: httpx2.AsyncClient
    clock: Callable[[], float] = time.time
    sessions: dict[str, Session] = field(default_factory=dict, repr=False)
    pending: dict[str, Pending] = field(default_factory=dict, repr=False)
    _service: dict[str, Any] | None = None

    async def service(self) -> dict[str, Any]:
        """The addresses of the sign-in service, read once."""
        if self._service is None:
            answer = await self.client.get(f"{self.config.issuer}/.well-known/openid-configuration")
            answer.raise_for_status()
            found = answer.json()
            if found.get("issuer", "").rstrip("/") != self.config.issuer:
                raise SignInError("The sign-in service is not the configured one.")
            self._service = found
        return self._service

    # signing in ----------------------------------------------------------------------

    async def begin(self) -> tuple[str, str]:
        """The address to send the browser to, and the state it must bring back."""
        service, now = await self.service(), self.clock()
        self.pending = {s: p for s, p in self.pending.items() if now - p.since < LOGIN_SECONDS}
        while len(self.pending) >= MAX_PENDING:
            del self.pending[next(iter(self.pending))]
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        self.pending[state] = Pending(nonce, verifier, now)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        query = {
            "client_id": self.config.client_id,
            "response_type": "code",
            "scope": self.config.scope,
            "redirect_uri": f"{self.public_url}/auth/callback",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge.rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return f"{service['authorization_endpoint']}?{urlencode(query)}", state

    async def finish(self, state: str, code: str) -> str:
        """Exchange the code for tokens and open a session; its id."""
        known = self.pending.pop(state, None)
        now = self.clock()
        if known is None or now - known.since > LOGIN_SECONDS:
            raise SignInError("This sign-in is no longer known. Please start again.")
        answer = await self._token(
            grant_type="authorization_code",
            code=code,
            redirect_uri=f"{self.public_url}/auth/callback",
            code_verifier=known.verifier,
        )
        if answer.status_code != 200:
            log.warning("no token at sign-in: %s", _error(answer))
            raise SignInError("The sign-in service did not confirm the sign-in.")
        body = answer.json()
        claims = self._claims(body.get("id_token", ""), known.nonce)
        self._drop_ended()
        session = secrets.token_urlsafe(32)
        name = str(claims.get("name") or claims.get("preferred_username") or "")
        self.sessions[session] = Session(
            name, body["access_token"], _expiry(body, now), body.get("refresh_token"), now, now
        )
        return session

    def _claims(self, token: str, nonce: str) -> dict[str, Any]:
        """The checked content of the ID token.

        It came straight from the service over TLS, so its signature need not be checked
        (OpenID Connect Core 3.1.3.7, 6). The core checks that of the access token.
        """
        try:
            part = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            audience = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
            good = (
                claims["iss"].rstrip("/") == self.config.issuer
                and self.config.client_id in audience
                and claims.get("azp", self.config.client_id) == self.config.client_id
                and claims["exp"] > self.clock() - 60
                and secrets.compare_digest(str(claims["nonce"]).encode(), nonce.encode())
            )
        except (IndexError, KeyError, ValueError, TypeError, AttributeError) as exc:
            raise SignInError("The answer of the sign-in service is not valid.") from exc
        if not good:
            raise SignInError("The answer of the sign-in service is not for this sign-in.")
        return dict(claims)

    # sessions ------------------------------------------------------------------------

    def session(self, key: str | None) -> Session:
        """The session of a request, which counts as use."""
        found, now = self.sessions.get(key or ""), self.clock()
        if found is None or self._ended(found, now):
            self.sessions.pop(key or "", None)
            raise SignedOutError
        found.used = now
        return found

    async def token(self, key: str | None, seconds: float = 0) -> str:
        """An access token that is still valid for so many seconds."""
        session = self.session(key)
        async with session.lock:  # a refresh token may be good for one use only
            if session.expires - self.clock() >= seconds + MARGIN_S:
                return session.access
            now = self.clock()
            answer = (
                await self._token(grant_type="refresh_token", refresh_token=session.refresh)
                if session.refresh
                else None
            )
            if answer is None or answer.status_code in (400, 401):
                self.sessions.pop(key or "", None)
                raise SignedOutError
            answer.raise_for_status()
            body = answer.json()
            session.access, session.expires = str(body["access_token"]), _expiry(body, now)
            session.refresh = body.get("refresh_token", session.refresh)
            return str(session.access)

    async def end(self, key: str | None) -> None:
        """End a session here. The user stays signed in at the service."""
        session = self.sessions.pop(key or "", None)
        if not session or not session.refresh:
            return
        data = {"token": session.refresh, "token_type_hint": "refresh_token"}
        try:
            service = await self.service()
            if "revocation_endpoint" in service:
                await self.client.post(service["revocation_endpoint"], data=data | self._client())
        except (httpx2.HTTPError, SignInError) as exc:  # it is forgotten here in any case
            log.warning("a sign-in was not revoked: %s", type(exc).__name__)

    async def leave(self) -> str | None:
        """The address where the user can sign out of the service itself, if it has one."""
        service = await self.service()
        back = f"{self.public_url}/auth/signed-out"
        if "end_session_endpoint" not in service:
            return None
        # without `id_token_hint`: that token would have to pass through the browser
        query = {"client_id": self.config.client_id, "post_logout_redirect_uri": back}
        return f"{service['end_session_endpoint']}?{urlencode(query)}"

    def _ended(self, session: Session, now: float) -> bool:
        return (
            now - session.used > self.config.idle_minutes * 60
            or now - session.created > self.config.max_hours * 3600
        )

    def _drop_ended(self) -> None:
        now = self.clock()
        self.sessions = {k: s for k, s in self.sessions.items() if not self._ended(s, now)}

    def _client(self) -> dict[str, str]:
        return {"client_id": self.config.client_id, "client_secret": self.secret}

    async def _token(self, **data: str) -> httpx2.Response:
        service = await self.service()
        return await self.client.post(service["token_endpoint"], data=data | self._client())


def _expiry(body: dict[str, Any], now: float) -> float:
    return now + float(body.get("expires_in", 60))


def _error(answer: httpx2.Response) -> str:
    try:
        return str(answer.json().get("error"))[:100]
    except (ValueError, AttributeError):
        return str(answer.status_code)
