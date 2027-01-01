"""The reference of a document (docs/spec.md 3.1)."""

from __future__ import annotations

from typing import Any

from pg_retrieve_chat.reference import reference


def of(metadata: dict[str, Any], *aliases: str, **more: Any) -> dict[str, str | None]:
    found = reference({"doc_id": "a1", "metadata": metadata, "aliases": list(aliases), **more})
    assert found
    return found


def test_authors_and_journal() -> None:
    authors = ["Doe, Jane", "Roe, R.", "Poe, E.", "Lee, A."]
    found = of({"authors": authors, "journal": "J. Widgets", "year": 2001}, "doi:10.1234/x(1)<2>")
    assert found["line"] == (
        "Jane Doe, R. Roe, E. Poe et al. (2001), J. Widgets, doi:10.1234/x(1)<2>"
    )
    assert found["publisher"] == "https://doi.org/10.1234/x(1)%3C2%3E"
    assert str(found["bibtex"]).startswith("@article{a1,\n  author = {Doe, Jane and Roe, R. and")


def test_a_collaboration_names_one_author() -> None:
    found = of({"authors": ["Doe, J.", "Roe, R."], "collaborations": ["WIDGET"]}, "report:W 95-1")
    assert found["line"] == "WIDGET Collaboration, W 95-1"
    assert "author = {Doe, J. and others}" in str(found["bibtex"])


def test_nothing_known_and_wrong_identifiers() -> None:
    assert reference({"doc_id": "a1", "metadata": None, "aliases": None}) is None
    assert reference({"metadata": {"year": 1999}, "aliases": ["doi:javascript:alert(1)"]}) is None


def test_bibtex_stays_one_entry() -> None:
    title = "50% of $m_W$ & x_1}\n}\n@misc{evil,"
    bibtex = str(of({"authors": ["Doe, J."]}, title=title, doc_id="a,b}")["bibtex"])
    assert "title = {{50\\% of $m_W$ \\& x\\_1  @miscevil,}}" in bibtex
    assert bibtex.startswith("@misc{a-b-,")
    assert bibtex.count("{") == bibtex.count("}")
