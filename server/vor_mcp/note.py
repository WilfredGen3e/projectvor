"""One note: YAML front matter plus markdown text (memory spec §5)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import SCHEMA_VERSION

# Order of the fields in the front matter, so that diffs in git stay calm.
FIELD_ORDER = [
    "id", "schema_version", "type", "title", "scope", "topics", "synonyms",
    "certainty", "confirmations", "counter_evidence", "origin", "status",
    "created", "last_confirmed", "last_used", "sources", "relations", "superseded_by",
]

# Fields only vor-mcp writes (spec §5). Claude supplies the rest through the tools.
SERVER_FIELDS = {
    "id", "schema_version", "certainty", "confirmations", "counter_evidence", "status",
    "created", "last_confirmed", "last_used", "sources", "superseded_by",
}

STATUSES = {"active", "conflict", "counter_evidence", "superseded", "merged", "archived"}

# Types without certainty fields.
WITHOUT_CERTAINTY = {"person", "project", "source", "journal"}

_FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.DOTALL)


class NoteError(ValueError):
    pass


TITLE_MAX = 120


def short_title(text: str) -> str:
    """The first sentence, cut at a word when it is too long for a title."""
    first = (Note(id="", type="", title="", text=text).first_sentence or text).strip()
    if len(first) <= TITLE_MAX:
        return first
    head = first[:TITLE_MAX - 1]
    return (head.rsplit(" ", 1)[0] if " " in head else head).rstrip(" ,.;:") + "…"


def slug(title: str, max_length: int = 50) -> str:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return (text[:max_length].rstrip("-")) or "note"


def _date(value) -> date | None:
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


@dataclass
class Note:
    id: str
    type: str
    title: str
    text: str = ""
    scope: str | None = None
    topics: list[str] = field(default_factory=list)
    synonyms: list[str] = field(default_factory=list)
    certainty: float | None = None
    confirmations: int = 0
    counter_evidence: int = 0
    origin: str | None = None
    status: str = "active"
    created: date | None = None
    last_confirmed: date | None = None
    last_used: date | None = None
    sources: list[str] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)
    superseded_by: str | None = None
    path: Path | None = None

    # ------------------------------------------------------------ reading and writing

    @classmethod
    def read(cls, path: Path) -> "Note":
        content = path.read_text(encoding="utf-8")
        m = _FRONTMATTER.match(content)
        if not m:
            raise NoteError(f"{path.name}: no front matter")
        try:
            header = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError as e:
            raise NoteError(f"{path.name}: front matter is not valid YAML: {e}") from e
        if not isinstance(header, dict) or not header.get("id") or not header.get("type"):
            raise NoteError(f"{path.name}: id or type is missing")
        return cls(
            id=str(header["id"]),
            type=str(header["type"]),
            title=str(header.get("title") or ""),
            text=m.group(2).strip("\n"),
            scope=header.get("scope"),
            topics=list(header.get("topics") or []),
            synonyms=list(header.get("synonyms") or []),
            certainty=None if header.get("certainty") is None else float(header["certainty"]),
            confirmations=int(header.get("confirmations") or 0),
            counter_evidence=int(header.get("counter_evidence") or 0),
            origin=header.get("origin"),
            status=str(header.get("status") or "active"),
            created=_date(header.get("created")),
            last_confirmed=_date(header.get("last_confirmed")),
            last_used=_date(header.get("last_used")),
            sources=[str(b) for b in header.get("sources") or []],
            relations=[dict(r) for r in header.get("relations") or []],
            superseded_by=header.get("superseded_by"),
            path=path,
        )

    def header(self) -> dict:
        values = {
            "id": self.id,
            "schema_version": SCHEMA_VERSION,
            "type": self.type,
            "title": self.title,
            "scope": self.scope,
            "topics": self.topics,
            "synonyms": self.synonyms,
            "certainty": self.certainty,
            "confirmations": self.confirmations,
            "counter_evidence": self.counter_evidence,
            "origin": self.origin,
            "status": self.status,
            "created": self.created,
            "last_confirmed": self.last_confirmed,
            "last_used": self.last_used,
            "sources": self.sources,
            "relations": self.relations,
            "superseded_by": self.superseded_by,
        }
        if self.type in WITHOUT_CERTAINTY:
            for field_name in ("certainty", "confirmations", "counter_evidence", "origin", "last_confirmed"):
                values.pop(field_name)
        # Leave out empty optional fields; always show the core.
        always = {"id", "schema_version", "type", "title", "status", "created"}
        if self.type not in WITHOUT_CERTAINTY:
            always |= {"certainty", "confirmations", "origin"}
        return {
            k: values[k] for k in FIELD_ORDER
            if k in values and (k in always or values[k] not in (None, [], 0))
        }

    def to_text(self) -> str:
        header = yaml.safe_dump(self.header(), allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)
        return f"---\n{header}---\n{self.text.strip()}\n"

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(self.to_text(), encoding="utf-8")
        temporary.replace(path)
        self.path = path

    def filename(self) -> str:
        if self.type == "journal":
            return f"{self.id}.md"
        return f"{self.id}-{slug(self.title)}.md"

    @property
    def first_sentence(self) -> str:
        flat = " ".join(self.text.split())
        m = re.match(r"(.+?[.!?])(\s|$)", flat)
        sentence = m.group(1) if m else flat
        return sentence[:200]
