"""The topics of a deployment (docs/spec.md 3.2): a file with a tree, read once at the start."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Id = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^\S(.*\S)?$")]


class TopicPage(BaseModel):
    """A document whose text describes the topic."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    collection: str
    doc_id: str


class Topic(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: Id
    title: str = Field(min_length=1, max_length=200)
    parent: str | None = None
    description: str = ""
    related: list[str] = []
    page: TopicPage | None = None


class Topics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    topics: list[Topic] = Field(min_length=1)

    @model_validator(mode="after")
    def _a_tree(self) -> Self:
        parents = {t.id: t.parent for t in self.topics}
        if len(parents) < len(self.topics):
            ids = [t.id for t in self.topics]
            twice = next(i for i in ids if ids.count(i) > 1)
            raise ValueError(f"the id {twice!r} is used twice")
        for topic in self.topics:
            for other in [topic.parent, *topic.related]:
                if other is not None and other not in parents:
                    raise ValueError(f"{topic.id!r} names {other!r}, which does not exist")
            if topic.id in topic.related:
                raise ValueError(f"{topic.id!r} is related to itself")
            above, at = {topic.id}, topic.parent
            while at is not None:
                if at in above:
                    raise ValueError(f"{topic.id!r} is in a loop")
                above.add(at)
                at = parents[at]
        return self

    def below(self, topic: str) -> list[str]:
        """The topic and all below it; empty if there is no such topic."""
        children: dict[str | None, list[str]] = {}
        for t in self.topics:
            children.setdefault(t.parent, []).append(t.id)
        found = [t.id for t in self.topics if t.id == topic]
        for at in found:  # grows while it is read
            found.extend(children.get(at, []))
        return found


def read_topics(path: Path) -> Topics:
    try:
        return Topics.model_validate_json(path.read_bytes())
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {type(exc).__name__}") from exc
    except ValidationError as exc:
        lines = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5]]
        raise ValueError(f"{path}: {'; '.join(lines)}") from exc
