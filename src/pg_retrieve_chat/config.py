"""Service configuration (docs/spec.md 9): one YAML file, named by PG_RETRIEVE_CHAT_CONFIG.

`${NAME}` in a value is taken from the environment. Secrets are named, never written here.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

CONFIG_FILE_VAR = "PG_RETRIEVE_CHAT_CONFIG"


class ConfigError(ValueError):
    """The configuration cannot be loaded or is invalid."""


def _web_address(value: str) -> str:
    parts = urlsplit(value)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or re.search(r"[\s;,'\"]", value)
    ):
        raise ValueError("must be an http or https address")
    return value.rstrip("/")


def _pdf_site(value: str) -> str:
    address = _web_address(value)
    if not address.startswith("https://"):
        raise ValueError("must be an https address")
    return address + "/"


def _library_template(value: str) -> str:
    if value.count("{url}") != 1 or not value.startswith("https://"):
        raise ValueError("must be an https address with {url} in it once")
    return value


Address = Annotated[str, AfterValidator(_web_address)]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(Section):
    host: str = "0.0.0.0"
    port: int = Field(8080, ge=1, le=65535)


class ServiceConfig(Section):
    url: Address
    timeout_seconds: float = Field(30, gt=0)


class PageConfig(Section):
    title: str = "Research chat"
    question: str = "What would you like to know?"
    intro: str = ""
    examples: list[str] = []
    notice: str = ""


class LibraryAccess(Section):
    """A way to a document through a library, for readers who have the right to it."""

    label: str
    template: Annotated[str, AfterValidator(_library_template)]
    hint: str = ""


class Config(Section):
    server: ServerConfig = ServerConfig()
    agent: ServiceConfig
    core: ServiceConfig
    page: PageConfig = PageConfig()
    pdf_sites: list[Annotated[str, AfterValidator(_pdf_site)]] = []
    library_access: list[LibraryAccess] = []
    open_rights: list[str] = []


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env
    path = env.get(CONFIG_FILE_VAR)
    if not path:
        raise ConfigError(f"{CONFIG_FILE_VAR} is not set")
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read {path}: {type(exc).__name__}") from exc
    try:
        return Config.model_validate(_expand(data, env))
    except ValidationError as exc:
        lines = [f"  {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        raise ConfigError("\n".join(["invalid configuration:", *lines])) from exc


def _expand(value: Any, env: Mapping[str, str]) -> Any:
    if isinstance(value, dict):
        return {k: _expand(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v, env) for v in value]
    if not isinstance(value, str):
        return value

    def named(match: re.Match[str]) -> str:
        if match[1] not in env:
            raise ConfigError(f"the environment has no {match[1]}")
        return env[match[1]]

    return re.sub(r"\$\{(\w+)\}", named, value)
