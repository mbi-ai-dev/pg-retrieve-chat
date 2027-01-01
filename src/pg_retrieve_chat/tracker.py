"""Issues at GitLab or GitHub (docs/spec.md 3.4): requests of users for the operators."""

from __future__ import annotations

import asyncio
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx2

from pg_retrieve_chat.config import TrackerConfig

log = logging.getLogger("pg_retrieve_chat.tracker")

ACCESS = "access-request"


@dataclass
class Tracker(ABC):
    """A place for issues. A further kind needs the two calls, and its own way to quote."""

    config: TrackerConfig
    token: str = field(repr=False)
    client: httpx2.AsyncClient
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @abstractmethod
    async def open_since(self, label: str, title: str) -> str | None:
        """When the open issue with exactly this title was made (ISO 8601), if there is one."""

    @abstractmethod
    async def _create(self, label: str, title: str, text: str) -> str:
        """Make an issue from Markdown; when it was made."""

    def quoted(self, text: str) -> str:
        """Text of a user, so that the tracker shows it and does nothing else with it."""
        return quoted(text)

    async def create_once(self, label: str, title: str, text: str) -> str:
        """Make an issue unless one with this title is open; when it was made."""
        async with self._lock:  # two clicks make one issue
            return await self.open_since(label, title) or await self._create(label, title, text)

    async def _call(self, method: str, path: str, headers: dict[str, str], **more: Any) -> Any:
        answer = await self.client.request(
            method, f"{self.config.url}{path}", headers=headers, **more
        )
        if not answer.is_success:
            log.warning("the tracker answered %s", answer.status_code)
            answer.raise_for_status()
        return answer.json()


class GitLab(Tracker):
    async def open_since(self, label: str, title: str) -> str | None:
        query = {"state": "opened", "labels": label, "per_page": "100"}
        return _since(await self._issues("GET", params=query), title)

    async def _create(self, label: str, title: str, text: str) -> str:
        # confidential: for the members of the project only, should it ever become public
        new = {"title": title, "description": text, "labels": label, "confidential": True}
        return str((await self._issues("POST", json=new))["created_at"])

    async def _issues(self, method: str, **more: Any) -> Any:
        path = f"/api/v4/projects/{quote(self.config.project, safe='')}/issues"
        return await self._call(method, path, {"PRIVATE-TOKEN": self.token}, **more)


class GitHub(Tracker):
    """Issues are as visible as the repository, so it has to be a private one."""

    async def open_since(self, label: str, title: str) -> str | None:
        # not by label: GitHub drops it without an error when the token may not set one
        return _since(await self._issues("GET", params={"state": "open", "per_page": "100"}), title)

    async def _create(self, label: str, title: str, text: str) -> str:
        new = {"title": title, "body": text, "labels": [label]}
        return str((await self._issues("POST", json=new))["created_at"])

    async def _issues(self, method: str, **more: Any) -> Any:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        return await self._call(method, f"/repos/{self.config.project}/issues", headers, **more)


KINDS: dict[str, type[Tracker]] = {"gitlab": GitLab, "github": GitHub}


def _since(issues: list[dict[str, Any]], title: str) -> str | None:
    return next((str(i["created_at"]) for i in issues if i["title"] == title), None)


def line(text: str | None) -> str:
    """Text of a user on one line."""
    return " ".join(_printable(text or "").split())


def quoted(text: str) -> str:
    """Text of a user as a block of code.

    Otherwise GitLab would carry out lines such as "/assign", and both would notify whom
    "@..." names and load pictures. The fence is longer than any in the text.
    """
    runs = [len(r) for r in re.findall(r"`+", text)]
    fence = "`" * max(3, 1 + max(runs, default=0))
    return f"{fence}text\n{_printable(text)}\n{fence}"


def _printable(text: str) -> str:
    text = re.sub(r"\r\n?|[\u0085\u2028\u2029]", "\n", text)
    return "".join(c for c in text if c == "\n" or c.isprintable())
