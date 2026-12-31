"""The colours of an instance, derived from one colour of its configuration (docs/spec.md 3).

White text stands on the list and, in the light theme, on buttons; links stand on the page.
Each shade is mixed with black or white until its text is readable (WCAG contrast), so any
colour can be given.
"""

from __future__ import annotations

RGB = tuple[float, float, float]
BLACK, WHITE = (0.0, 0.0, 0.0), (255.0, 255.0, 255.0)
DARK_PAGE = (0x11, 0x1A, 0x1D)  # --bg of the dark theme in style.css


def _luminance(colour: RGB) -> float:
    parts = [c / 255 for c in colour]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: RGB, b: RGB) -> float:
    low, high = sorted((_luminance(a), _luminance(b)))
    return (high + 0.05) / (low + 0.05)


def parse(value: str) -> RGB:
    """A colour written as #rrggbb."""
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def shade(colour: RGB, towards: RGB, against: RGB, least: float) -> str:
    """The colour, mixed with `towards` only as far as the contrast with `against` needs."""
    mixed = colour
    for step in range(101):
        mixed = (
            round(colour[0] + (towards[0] - colour[0]) * step / 100),
            round(colour[1] + (towards[1] - colour[1]) * step / 100),
            round(colour[2] + (towards[2] - colour[2]) * step / 100),
        )
        if contrast(mixed, against) >= least:
            break
    return "#{:02x}{:02x}{:02x}".format(*map(int, mixed))


def theme(value: str | None) -> str:
    """The style sheet of an instance; empty without a colour, so style.css stands."""
    if value is None:
        return ""
    colour = parse(value)
    # 6.2: the grey text on the list then still has 4.5. 5: links on a light grey, too.
    side, side_dark = (shade(colour, BLACK, WHITE, least) for least in (6.2, 12))
    act, act_dark = shade(colour, BLACK, WHITE, 5), shade(colour, WHITE, DARK_PAGE, 8)
    return (
        f":root{{--side:light-dark({side},{side_dark});"
        f"--act:light-dark({act},{act_dark});--new:{side}}}\n"
    )
