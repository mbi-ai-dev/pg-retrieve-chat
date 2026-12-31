from __future__ import annotations

import re

import pytest

from pg_retrieve_chat.colour import DARK_PAGE, WHITE, contrast, parse, theme


@pytest.mark.parametrize("given", ["#307BBF", "#ffe45c", "#000000", "#ffffff", "#0b6275"])
def test_text_stays_readable_with_any_colour(given: str) -> None:
    side, side_dark, act, act_dark, _new = map(parse, re.findall(r"#[0-9a-f]{6}", theme(given)))
    assert contrast(side, WHITE) >= 6.2
    assert contrast(side, parse("#cfe0e3")) >= 4.5
    assert contrast(side_dark, WHITE) >= 12
    assert contrast(act, WHITE) >= 5
    assert contrast(act_dark, DARK_PAGE) >= 8


def test_without_a_colour_nothing_is_changed() -> None:
    assert theme(None) == ""
