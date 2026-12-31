from __future__ import annotations

from pathlib import Path

import pytest

from pg_retrieve_chat.cli import SECRET_VAR, _access
from pg_retrieve_chat.config import CONFIG_FILE_VAR, Config, ConfigError, load_config

BASE = "agent: {url: 'http://agent:8080/'}\ncore: {url: '${CORE}'}\n"

SIGN_IN = "sign_in: {issuer: 'https://id.example.org', client_id: chat}\n"


def load(tmp_path: Path, text: str) -> Config:
    file = tmp_path / "chat.yaml"
    file.write_text(text)
    return load_config({CONFIG_FILE_VAR: str(file), "CORE": "http://core:8080"})


def test_a_configuration_is_read(tmp_path: Path) -> None:
    config = load(tmp_path, BASE + "pdf_sites: ['https://arxiv.org/pdf']\n")
    assert (config.agent.url, config.core.url) == ("http://agent:8080", "http://core:8080")
    assert config.pdf_sites == ["https://arxiv.org/pdf/"]


def test_pictures_are_beside_the_configuration(tmp_path: Path) -> None:
    (tmp_path / "logo.png").write_bytes(b"")
    config = load(tmp_path, BASE + "page: {logo: logo.png}\n")
    assert (config.page.logo, config.page.icon) == (tmp_path / "logo.png", None)


@pytest.mark.parametrize(
    "more",
    [
        "colour: red",
        "pdf_sites: ['https://a.org; script-src *']",
        "pdf_sites: ['http://a.org']",
        "library_access: [{label: L, template: 'https://proxy.org/'}]",
        "page: {title: '${MISSING}'}",
        "page: {logo: missing.svg}",
        "page: {logo: chat.yaml}",
        "page: {color: red}",
        "page: {color: '#fff;} body{'}",
        SIGN_IN,
        SIGN_IN + "server: {public_url: 'http://chat.example.org'}",
        SIGN_IN + "server: {public_url: 'https://chat.example.org/sub'}",
        "sign_in: {issuer: 'https://id.example.org', client_id: c, scope: email}\n"
        "server: {public_url: 'https://chat.example.org'}",
    ],
)
def test_mistakes_are_refused(tmp_path: Path, more: str) -> None:
    with pytest.raises(ConfigError):
        load(tmp_path, BASE + more)


def test_sign_in_or_test_mode_but_not_both(monkeypatch: pytest.MonkeyPatch) -> None:
    both = {"agent": {"url": "http://a"}, "core": {"url": "http://c"}}
    plain = Config.model_validate(both)
    signed = Config.model_validate(
        {
            **both,
            "server": {"public_url": "https://chat.example.org"},
            "sign_in": {"issuer": "https://id.example.org", "client_id": "chat"},
        }
    )
    monkeypatch.delenv("PG_RETRIEVE_TOKEN", raising=False)
    monkeypatch.delenv(SECRET_VAR, raising=False)
    for config in (plain, signed):
        with pytest.raises(ConfigError):
            _access(config, 1)
    monkeypatch.setenv(SECRET_VAR, "hidden")
    assert _access(signed, 1) == "hidden"
    monkeypatch.setenv("PG_RETRIEVE_TOKEN", "t")
    with pytest.raises(ConfigError):
        _access(signed, 1)
