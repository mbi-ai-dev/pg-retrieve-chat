"""Command line: run the chat server."""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from collections.abc import Sequence

from pg_retrieve_chat import __version__
from pg_retrieve_chat.config import ConfigError, load_config


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pg-retrieve-chat", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_subparsers(dest="command", required=True).add_parser("serve", help="run it")
    parser.parse_args(argv)
    try:
        return _serve()
    except ConfigError as exc:
        print(f"pg-retrieve-chat: {exc}", file=sys.stderr)
        return 2


def _serve() -> int:
    import uvicorn

    from pg_retrieve_chat.app import create_app

    config = load_config()
    token = os.environ.get("PG_RETRIEVE_TOKEN")
    if not token:
        raise ConfigError("PG_RETRIEVE_TOKEN is not set; sign-in is not built yet")
    key = os.environ.get("PG_RETRIEVE_CHAT_KEY") or secrets.token_urlsafe(24)
    host, port = config.server.host, config.server.port
    print("Test mode: everyone with this address acts with the rights of the one token.")
    print(f"  http://localhost:{port}/?key={key}", flush=True)
    uvicorn.run(
        create_app(config, token=token, key=key),
        host=host,
        port=port,
        access_log=False,  # the first address holds the key
        log_level="warning",
        timeout_graceful_shutdown=5,
    )
    return 0
