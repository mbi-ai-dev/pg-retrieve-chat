"""Issues at a GitLab server (docs/spec.md 3.4): requests of users for the operators."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx2

from pg_retrieve_chat.config import TrackerConfig

log = logging.getLogger("pg_retrieve_chat.tracker")

ACCESS = "access-request"


@dataclass
class Tracker:
    config: TrackerConfig
    token: str = field(repr=False)
    client: httpx2.AsyncClient
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def open_since(self, label: str, title: str) -> str | None:
        """When the open issue with exactly this title was made, if there is one."""
        query = {"state": "opened", "labels": label, "per_page": "100"}
        for issue in await self._call("GET", params=query):
            if issue["title"] == title:
                return str(issue["created_at"])
        return None

    async def create_once(self, label: str, title: str, text: str) -> str:
        """Make an issue unless one with this title is open; when it was made."""
        async with self._lock:  # two clicks make one issue
            since = await self.open_since(label, title)
            if since:
                return since
            # confidential: for the members of the project only, should it ever become public
            new = {"title": title, "description": text, "labels": label, "confidential": True}
            return str((await self._call("POST", json=new))["created_at"])

    async def _call(self, method: str, **more: Any) -> Any:
        project = quote(self.config.project, safe="")
        answer = await self.client.request(
            method,
            f"{self.config.url}/api/v4/projects/{project}/issues",
            headers={"PRIVATE-TOKEN": self.token},
            **more,
        )
        if not answer.is_success:
            log.warning("the tracker answered %s", answer.status_code)
            answer.raise_for_status()
        return answer.json()


def line(text: str | None) -> str:
    """Text of a user on one line."""
    return " ".join(_printable(text or "").split())


def quoted(text: str) -> str:
    """Text of a user as a block of code.

    Otherwise GitLab would carry out lines such as "/assign", notify whom "@..." names, and
    load pictures. The fence is longer than any in the text.
    """
    runs = [len(r) for r in re.findall(r"`+", text)]
    fence = "`" * max(3, 1 + max(runs, default=0))
    return f"{fence}text\n{_printable(text)}\n{fence}"


def _printable(text: str) -> str:
    text = re.sub(r"\r\n?|[\u0085\u2028\u2029]", "\n", text)
    return "".join(c for c in text if c == "\n" or c.isprintable())
