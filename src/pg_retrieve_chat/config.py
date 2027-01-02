"""Service configuration (docs/spec.md 9): one YAML file, named by PG_RETRIEVE_CHAT_CONFIG.

`${NAME}` in a value is taken from the environment. Secrets are named, never written here.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from pg_retrieve_chat.topics import Topics, read_topics

CONFIG_FILE_VAR = "PG_RETRIEVE_CHAT_CONFIG"
PICTURES = {".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}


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


def _picture(value: Path, info: ValidationInfo) -> Path:
    """A picture of the deployment, relative to the configuration file."""
    if value.suffix.lower() not in PICTURES:
        raise ValueError(f"must be one of {', '.join(PICTURES)}")
    path = Path((info.context or {}).get("folder", ".")) / value
    try:
        path.open("rb").close()
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {type(exc).__name__}") from exc
    return path


Picture = Annotated[Path, AfterValidator(_picture)]
Address = Annotated[str, AfterValidator(_web_address)]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ServerConfig(Section):
    host: str = "0.0.0.0"
    port: int = Field(8080, ge=1, le=65535)
    public_url: Address | None = None


class SignInConfig(Section):
    """The sign-in service (OIDC). The client secret comes from the environment."""

    issuer: Address
    client_id: str
    name: str = Field("the sign-in service", min_length=1, max_length=40)  # as users know it
    scope: str = "openid"
    idle_minutes: float = Field(120, gt=0)
    max_hours: float = Field(10, gt=0)

    @field_validator("scope")
    @classmethod
    def _openid(cls, value: str) -> str:
        if "openid" not in value.split():
            raise ValueError("must contain openid")
        return value


class ServiceConfig(Section):
    url: Address
    timeout_seconds: float = Field(30, gt=0)


class PageConfig(Section):
    title: str = "Research chat"
    subtitle: str = ""
    logo: Picture | None = None
    icon: Picture | None = None
    color: str | None = Field(None, pattern=r"^#[0-9A-Fa-f]{6}$")
    """One colour of the instance; the page derives its shades from it."""
    question: str = "What would you like to know?"
    intro: str = ""
    examples: list[str] = []
    notice: str = ""


class LibraryAccess(Section):
    """A way to a document through a library, for readers who have the right to it."""

    label: str
    template: Annotated[str, AfterValidator(_library_template)]
    hint: str = ""


RESERVED = ("title", "folder", "topic", "sort", "cursor", "find", "view")
"""What else stands beside the filters in a request or in the address of the page."""


class DocumentFilter(Section):
    """A field of the documents to filter and sort the list by."""

    field: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    label: str
    values: list[str] = []
    """To choose from; everybody who can sign in sees them."""


class DocumentsConfig(Section):
    filters: list[DocumentFilter] = []
    links: list[str] = ["{url}"]
    """Templates over a document's `source`, as the agent's `citations.links`."""
    pictures: Path | None = None
    """A folder with the pictures that the texts refer to, each by its path in there."""

    @field_validator("filters")
    @classmethod
    def _distinct(cls, value: list[DocumentFilter]) -> list[DocumentFilter]:
        names = [f.field for f in value] + [*RESERVED]
        if len(set(names)) < len(names):
            raise ValueError(f"a field twice, or one of {', '.join(RESERVED)}")
        return value


class TopicsConfig(Section):
    """The topic browser. The file is relative to the configuration file."""

    file: Path
    field: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    """The field of the documents that holds the ids of their topics."""

    @field_validator("file")
    @classmethod
    def _readable(cls, value: Path, info: ValidationInfo) -> Path:
        path = Path((info.context or {}).get("folder", ".")) / value
        read_topics(path)
        return path

    @cached_property
    def tree(self) -> Topics:
        return read_topics(self.file)


class TrackerConfig(Section):
    """Where the requests of users become issues. The token comes from the environment."""

    kind: Literal["gitlab", "github"]
    url: Address
    """The server; for github.com its API, https://api.github.com."""
    project: str = Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
    """The path, such as `group/name`; for GitLab also the number."""
    timeout_seconds: float = Field(10, gt=0)


class AccessRequestsConfig(Section):
    """The window for users who may not read anything."""

    intro: str = "You do not have access yet. You can ask for it here."
    notice: str = Field(min_length=1)
    """Who receives the request, where it is kept and for how long."""
    instructions: str = ""
    """Stands in the issue, for those who decide, for example where the group is managed."""


class Config(Section):
    server: ServerConfig = ServerConfig()
    agent: ServiceConfig
    core: ServiceConfig
    turn_seconds: float = Field(300, gt=0)
    """The agent's time limit for one answer; a token must last as long."""
    sign_in: SignInConfig | None = None
    page: PageConfig = PageConfig()
    pdf_sites: list[Annotated[str, AfterValidator(_pdf_site)]] = []
    library_access: list[LibraryAccess] = []
    documents: DocumentsConfig = DocumentsConfig()
    topics: TopicsConfig | None = None
    tracker: TrackerConfig | None = None
    access_requests: AccessRequestsConfig | None = None
    open_rights: list[str] = []

    @model_validator(mode="after")
    def _reachable(self) -> Self:
        if self.sign_in:
            parts = urlsplit(self.server.public_url or "")
            if parts.path or not parts.netloc:
                raise ValueError("sign_in needs server.public_url, an address without a path")
            if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
                raise ValueError("server.public_url must be https")
        if self.access_requests and not (self.tracker and self.sign_in):
            raise ValueError("access_requests needs tracker and sign_in")
        return self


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
        return Config.model_validate(_expand(data, env), context={"folder": Path(path).parent})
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
