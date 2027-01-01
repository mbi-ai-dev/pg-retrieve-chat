"""The reference of a document, from what the core stores about it (docs/spec.md 3.1)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

DOI = re.compile(r"10\.[0-9]{4,9}/\S+")
ARXIV = re.compile(r"[0-9]{4}\.[0-9]{4,5}|[a-z-]+(\.[a-z]{2})?/[0-9]{7}", re.IGNORECASE)
NAMED = 3  # authors written out in the line; BibTeX names more
LISTED = 10


def reference(document: dict[str, Any]) -> dict[str, str | None] | None:
    """A line to read, the address at the publisher, and BibTeX. None if little is known."""
    metadata = document.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    ids = identifiers(document.get("aliases"))
    doi = ids.get("doi", "")
    doi = doi if DOI.fullmatch(doi) else ""
    arxiv = ids.get("arxiv", "")
    arxiv = arxiv if ARXIV.fullmatch(arxiv) else ""
    report = ids.get("report", "")
    authors, groups = texts(metadata.get("authors")), texts(metadata.get("collaborations"))
    journal = next(iter(texts(metadata.get("journal"))), "")
    year = next(iter(texts(metadata.get("year"))), "")
    if not (authors or groups or doi or arxiv or report):
        return None

    who = " and ".join(collaboration(g) for g in groups[:NAMED])
    if not who and authors:
        who = ", ".join(spoken(a) for a in authors[:NAMED])
        who += " et al." if len(authors) > NAMED else ""
    line = [
        f"{who} ({year})" if who and year else who or year,
        journal,
        report if not (doi or arxiv) else "",
        f"arXiv:{arxiv}" if arxiv else "",
        f"doi:{doi}" if doi else "",
    ]
    title = next(iter(texts(document.get("title"))), "")
    shown = authors[: 1 if groups else LISTED]
    names = [*shown, *(["others"] if len(authors) > len(shown) else [])]
    entry = {
        "author": escaped(" and ".join(names))
        if names
        else " and ".join(f"{{{escaped(g)}}}" for g in groups),
        "collaboration": escaped(", ".join(groups)),
        "title": f"{{{escaped(title)}}}" if title else "",
        "journal": escaped(journal),
        "year": escaped(year),
        "reportNumber": escaped(report),
        "eprint": arxiv,
        "archivePrefix": "arXiv" if arxiv else "",
        "doi": escaped(doi),
    }
    return {
        "line": ", ".join(part for part in line if part),
        "publisher": f"https://doi.org/{quote(doi, safe='/:;().-_')}" if doi else None,
        "bibtex": bibtex("article" if journal else "misc", str(document.get("doc_id", "")), entry),
    }


def identifiers(aliases: Any) -> dict[str, str]:
    """The first of each kind, from `doi:10.1/x`."""
    found: dict[str, str] = {}
    for alias in texts(aliases):
        scheme, _, value = alias.partition(":")
        found.setdefault(scheme, value)
    return found


def texts(value: Any) -> list[str]:
    """What is text or a number in a field, each on one line."""
    values = value if isinstance(value, list) else [value]
    lines = [" ".join(str(v).split()) for v in values if isinstance(v, str | int)]
    return [line for line in lines if line]


def collaboration(name: str) -> str:
    return name if "collaboration" in name.lower() else f"{name} Collaboration"


def spoken(name: str) -> str:
    """`Doe, Jane` as `Jane Doe`."""
    last, _, first = name.partition(", ")
    return f"{first} {last}" if first else name


def bibtex(kind: str, key: str, entry: dict[str, str]) -> str:
    key = re.sub(r"[^A-Za-z0-9:._-]", "-", key)
    fields = ",\n".join(f"  {name} = {{{v}}}" for name, v in entry.items() if v)
    return f"@{kind}{{{key},\n{fields}\n}}\n"


def escaped(value: str) -> str:
    """Keep formulas; escape what LaTeX reads as a command, and braces that do not match."""
    if value.count("{") != value.count("}") or re.match(r"[^{]*\}", value):
        value = value.replace("{", "").replace("}", "")
    parts = re.split(r"(\$[^$]+\$)", value)
    return "".join(
        part if i % 2 else re.sub(r"(?<!\\)([&%#_$])", r"\\\1", part)
        for i, part in enumerate(parts)
    )
