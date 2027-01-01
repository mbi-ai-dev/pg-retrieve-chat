"""Command line: run the chat server."""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from collections.abc import Sequence

from pg_retrieve_chat import __version__
from pg_retrieve_chat.access import TestMode
from pg_retrieve_chat.config import Config, ConfigError, load_config

SECRET_VAR = "PG_RETRIEVE_CHAT_CLIENT_SECRET"
TRACKER_VAR = "PG_RETRIEVE_CHAT_TRACKER_TOKEN"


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


def _access(config: Config, port: int) -> TestMode | str:
    """The client secret for the sign-in, or the test mode; never both."""
    token, secret = os.environ.get("PG_RETRIEVE_TOKEN"), os.environ.get(SECRET_VAR)
    if config.sign_in:
        if token:
            raise ConfigError("PG_RETRIEVE_TOKEN (test mode) and sign_in exclude each other")
        if not secret:
            raise ConfigError(f"{SECRET_VAR} is not set")
        return secret
    if not token:
        raise ConfigError("configure sign_in, or set PG_RETRIEVE_TOKEN for the test mode")
    key = os.environ.get("PG_RETRIEVE_CHAT_KEY") or secrets.token_urlsafe(24)
    print("Test mode: everyone with this address acts with the rights of the one token.")
    print(f"  http://localhost:{port}/?key={key}", flush=True)
    return TestMode(token, key)


def _serve() -> int:
    import uvicorn

    from pg_retrieve_chat.app import create_app

    config = load_config()
    host, port = config.server.host, config.server.port
    access = _access(config, port)
    tracker_token = os.environ.get(TRACKER_VAR, "")
    if config.tracker and not tracker_token:
        raise ConfigError(f"{TRACKER_VAR} is not set")
    uvicorn.run(
        create_app(config, access, tracker_token),
        host=host,
        port=port,
        access_log=False,  # the first address holds the key
        log_level="warning",
        timeout_graceful_shutdown=5,
    )
    return 0
