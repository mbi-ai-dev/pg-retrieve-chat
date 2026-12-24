from __future__ import annotations

from pathlib import Path

import pytest

from pg_retrieve_chat.config import CONFIG_FILE_VAR, Config, ConfigError, load_config

BASE = "agent: {url: 'http://agent:8080/'}\ncore: {url: '${CORE}'}\n"


def load(tmp_path: Path, text: str) -> Config:
    file = tmp_path / "chat.yaml"
    file.write_text(text)
    return load_config({CONFIG_FILE_VAR: str(file), "CORE": "http://core:8080"})


def test_a_configuration_is_read(tmp_path: Path) -> None:
    config = load(tmp_path, BASE + "pdf_sites: ['https://arxiv.org/pdf']\n")
    assert (config.agent.url, config.core.url) == ("http://agent:8080", "http://core:8080")
    assert config.pdf_sites == ["https://arxiv.org/pdf/"]


@pytest.mark.parametrize(
    "more",
    [
        "colour: red",
        "pdf_sites: ['https://a.org; script-src *']",
        "pdf_sites: ['http://a.org']",
        "library_access: [{label: L, template: 'https://proxy.org/'}]",
        "page: {title: '${MISSING}'}",
    ],
)
def test_mistakes_are_refused(tmp_path: Path, more: str) -> None:
    with pytest.raises(ConfigError):
        load(tmp_path, BASE + more)
