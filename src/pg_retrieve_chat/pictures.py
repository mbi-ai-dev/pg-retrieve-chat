"""Pictures that belong to a document's text (docs/spec.md 3.1, 6), from a folder of the deployment.

The name comes from the browser. It is used only if the text that the user may read contains it,
and only for a picture below the folder.
"""

from __future__ import annotations

import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

log = logging.getLogger("pg_retrieve_chat")

TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
TYPES |= {".svg": "image/svg+xml"}
POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; sandbox"
"""For a picture opened by itself: an SVG can hold scripts and addresses, and is not trusted."""

LARGEST = 20_000_000
SECONDS = 10.0


class Pictures:
    """Reads in threads of its own: a network folder that hangs must not stop the chat."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.pool = ThreadPoolExecutor(8, thread_name_prefix="pictures")

    async def read(self, link: str) -> tuple[bytes, str] | None:
        """The picture and its type, or None."""
        asked = asyncio.get_running_loop().run_in_executor(self.pool, self._read, link)
        try:
            return await asyncio.wait_for(asked, SECONDS)
        except TimeoutError:
            log.warning("the folder of the pictures does not answer")
            return None

    def _read(self, link: str) -> tuple[bytes, str] | None:
        name = inside(link)
        if name is None:
            return None
        try:
            folder = self.folder.resolve()
            path = (folder / name).resolve()
            if not path.is_relative_to(folder) or path.stat().st_size > LARGEST:
                return None
            return path.read_bytes(), TYPES[path.suffix.lower()]
        except (OSError, KeyError, ValueError):
            return None


def inside(link: str) -> str | None:
    """The path below the folder: a relative link without the steps up at its beginning."""
    name = re.sub(r"^(\.\.?/)+", "", link)
    parts = name.split("/")
    if re.search(r"[:\\?#%\x00-\x1f]", name) or any(p in ("", ".", "..") for p in parts):
        return None
    return name if Path(name).suffix.lower() in TYPES else None


def shown_in(text: str, link: str) -> bool:
    return re.search(rf"!\[[^\]]*\]\({re.escape(link)}\)", text) is not None
