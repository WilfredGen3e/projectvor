"""The memory core: all read and write actions on vor-brain.

Code computes, Claude judges (spec §1). `remember` finds candidates that resemble new knowledge itself and asks
Claude for a verdict (new, same, addition or pushback); certainty, IDs, dates and status
are computed only by this module.

Every write action: write lock → update notes → log → index → INDEX.md → git commit.
"""

from __future__ import annotations

import re
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

from . import git_brain, log, certainty
from .config import Config, load
from .ids import DIRS, PREFIXES, Counter, journal_id
from .index import Index
from .note import WITHOUT_CERTAINTY, Note
from .slot import SlotTimeout, write_lock

VERDICTS = ("new", "same", "addition", "pushback")
ORIGINS = ("user_explicit", "user_casual", "external", "derived")
INVERSE_KIND = {
    "belongs_to": "contains", "about": "mentioned_in", "supports": "supported_by",
    "contradicts": "contradicted_by", "follows_from": "leads_to", "complements": "supplemented_by",
    "replaces": "superseded_by", "decided_based_on": "basis_for", "source": "source_of",
}
_ID = re.compile(r"^(?:[KVIBLPJS]-\d{6}|D-\d{4}-\d{2}-\d{2})$")

# Never store (PRD: passwords, tokens, keys). Better too strict once than a leak in git.
SECRET_PATTERNS = [
    re.compile(r"(?i)\b(password|passwd|wachtwoord|secret|api[_-]?key|client[_-]?secret|token)\b\s*[:=]\s*\S{6,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}"),  # Telegram bot token
]


class MemoryFault(ValueError):
    """An error that Claude can explain to the user or fix itself."""


def looks_secret(text: str) -> bool:
    return any(p.search(text) for p in SECRET_PATTERNS)


def _trigrams(text: str) -> set[str]:
    flat = " ".join(re.findall(r"\w+", text.lower()))
    return {flat[i:i + 3] for i in range(max(0, len(flat) - 2))}


def similarity(a: str, b: str) -> float:
    ta, tb = _trigrams(a), _trigrams(b)
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 3)


class Memory:
    def __init__(self, brain: str | Path | None = None, *, today: Callable[[], date] = date.today,
                 commit: bool = True, scopes: Iterable[str] | None = None, profile: str | None = None):
        self.cfg: Config = load(brain)
        self.brain = self.cfg.brain
        if not (self.brain / ".vor").is_dir():
            raise MemoryFault(f"{self.brain} is not a vor-brain; run `vor setup`")
        self.inst = self.cfg.settings
        # Scope filter (ADR 0007): None = everything (the owner); otherwise only these scopes. A note outside the
        # filter is invisible to this session: the same message as "does not exist".
        self.scopes: frozenset[str] | None = None
        # Name of the restricted profile (VOR_PROFILE): determines which own journal and which inbox origin.
        self.profile = profile if profile and re.fullmatch(r"[a-z0-9_]{1,40}", profile) else None
        if scopes is not None:
            chosen = frozenset(k.strip() for k in scopes if k and k.strip())
            unknown = chosen - set(self.inst["scopes"])
            if unknown:
                raise MemoryFault(f"unknown scope in the filter: {', '.join(sorted(unknown))}")
            self.scopes = chosen
        self.today = today
        self.commit_on = commit
        self.index = Index(self.brain)
        self.counter = Counter(self.brain / ".vor" / "counter.json")
        self.index.ensure_current()

    def close(self) -> None:
        self.index.close()

    # ------------------------------------------------------------ helpers

    @contextmanager
    def _writing(self):
        try:
            with write_lock(self.brain / ".vor"):
                self.index.ensure_current(under_slot=True)
                yield
        except SlotTimeout:
            raise MemoryFault("the memory is busy with another write action; try again in a moment") from None

    def _ready(self, message: str, changed: list[Note]) -> None:
        for n in changed:
            self.index.update_note(n)
        from .index_md import write_index_md  # late: avoids a circular import
        write_index_md(self)
        self.index.update_signature()
        if self.commit_on:
            git_brain.commit(self.brain, message)

    def _get(self, id_: str) -> Note:
        if not isinstance(id_, str) or not _ID.match(id_):
            raise MemoryFault(f"'{id_}' is not a valid ID (e.g. K-000123)")
        path = self.index.path(id_)
        if not path or not path.exists():
            self.index.rebuild()
            path = self.index.path(id_)
        if not path or not path.exists():
            raise MemoryFault(f"{id_} does not exist")
        return Note.read(path)

    def _path_for(self, n: Note) -> Path:
        if n.status in ("archived", "superseded", "merged"):
            return self.brain / "archive" / n.filename()
        return self.brain / DIRS[n.type] / n.filename()

    def _save(self, n: Note) -> None:
        """Write the note to the right folder; move it if its status requires that."""
        target = self._path_for(n)
        old = n.path
        n.write(target)
        if old and old.exists() and old.resolve() != target.resolve():
            old.unlink()

    def effective(self, n: Note | dict) -> float | None:
        z = n.certainty if isinstance(n, Note) else n["certainty"]
        if z is None:
            return None
        type_ = n.type if isinstance(n, Note) else n["type"]
        lb = n.last_confirmed if isinstance(n, Note) else n["last_confirmed"]
        if isinstance(lb, str):
            lb = date.fromisoformat(lb)
        if lb is None:
            return z
        return certainty.effective(z, lb, type_, self.inst, self.today())

    def _scope_items(self) -> list[str]:
        """The scopes this session may name (for error messages); the rest stays invisible."""
        return [k for k in self.inst["scopes"] if self.scopes is None or k in self.scopes]

    def visible(self, scope: str | None, type_: str) -> bool:
        if self.scopes is None:
            return True
        if type_ in ("journal", "source") or scope is None:
            return False  # journal and sources have no scope; they are for the owner
        return scope in self.scopes

    def _get_visible(self, id_: str) -> Note:
        """Like _get, but for what a session asks for itself: outside the filter does not exist."""
        n = self._get(id_)
        if not self.visible(n.scope, n.type):
            raise MemoryFault(f"{id_} does not exist")
        return n

    def _short(self, n: Note) -> dict:
        out = {"id": n.id, "type": n.type, "title": n.title, "status": n.status}
        if n.certainty is not None:
            out["certainty"] = self.effective(n)
        return out

    def _source_id(self, source: str) -> str:
        """A source may be an S-ID or a short description; it then becomes a source note."""
        source = source.strip()
        if re.match(r"^(conversation|derived):\d{4}-\d{2}-\d{2}$", source):
            return source  # what the user says themselves: no separate source note, but counted per day
        if re.match(r"^S-\d{6}$", source):
            self._get(source)
            return source
        if looks_secret(source):
            raise MemoryFault("the source seems to contain a secret; do not store passwords or tokens")
        existing = self.index.source_with_title(source)
        if existing:
            return existing
        n = Note(id=self.counter.new("source"), type="source", title=source[:120], text=source,
                    created=self.today())
        self._save(n)
        self.index.update_note(n)
        log.write(self.brain, "creation", id=n.id, by="vor-mcp")
        return n.id

    def _ceiling(self, ids: list[str]) -> float:
        values = [self.effective(self._get(i)) for i in ids]
        values = [w for w in values if w is not None]
        return min(values) if values else 1.0

    def _default_source(self, origin: str) -> str:
        # Repetition by the user on another day counts as confirmation; on the same day it does not.
        if origin.startswith("user"):
            return f"conversation:{self.today().isoformat()}"
        if origin == "derived":
            return f"derived:{self.today().isoformat()}"
        raise MemoryFault("give a source (URL, document or S-ID) for origin external")

    def _check_entry(self, *, type_: str, origin: str, scope: str | None,
                           topics: list[str], text: str, title: str) -> None:
        if type_ not in PREFIXES or type_ == "source":
            allowed = ", ".join(t for t in PREFIXES if t != "source")
            raise MemoryFault(f"unknown type '{type_}'; choose from {allowed} (journal via the journal tool)")
        if type_ not in WITHOUT_CERTAINTY and origin not in ORIGINS:
            raise MemoryFault(f"unknown origin '{origin}'; choose from {', '.join(ORIGINS)}")
        scopes = self._scope_items()
        if scope not in scopes:
            raise MemoryFault(f"scope '{scope}' does not exist; choose from {', '.join(scopes)}")
        fixed = self.inst.get("topics") or []
        unknown = [o for o in topics if fixed and o not in fixed]
        if unknown:
            raise MemoryFault(
                f"topic(s) {', '.join(unknown)} are not in the fixed list ({', '.join(fixed)}); "
                "leave them out or suggest to the user to add them"
            )
        if not text.strip():
            raise MemoryFault("text is empty")
        if looks_secret(text) or looks_secret(title):
            raise MemoryFault("this seems to contain a password, token or key; Vör never stores that")

    # ------------------------------------------------------------ remember

    def candidates(self, text: str, type_: str, *, max_: int = 3) -> list[dict]:
        threshold = float(self.inst["similarity_threshold"])
        out = []
        for id_, _ in self.index.search(text, limit=20 if self.scopes is None else 200):
            row = self.index.row(id_)
            if not row or row["type"] != type_ or row["status"] in ("superseded", "merged"):
                continue
            if not self.visible(row["scope"], row["type"]):
                continue
            n = Note.read(Path(row["path"]))
            score = similarity(text, f"{n.title} {n.text}")
            if score >= threshold:
                out.append({**self._short(n), "first_sentence": n.first_sentence, "similarity": score})
        out.sort(key=lambda k: k["similarity"], reverse=True)
        return out[:max_]

    def remember(self, text: str, *, title: str | None = None, type_: str = "knowledge",
                origin: str = "user_casual", scope: str | None = None,
                topics: list[str] | None = None, synonyms: list[str] | None = None,
                source: str | None = None, verdict: str | None = None, target: str | None = None,
                follows_from: list[str] | None = None) -> dict:
        text = text.strip()
        follows_from = list(dict.fromkeys(follows_from or []))
        if type_ == "insight" and not follows_from:
            raise MemoryFault("an insight always follows from other notes; pass follows_from=[IDs]")
        title = (title or Note(id="", type=type_, title="", text=text).first_sentence or text)[:120].strip()
        topics = list(topics or [])
        self._check_entry(type_=type_, origin=origin, scope=scope, topics=topics,
                                text=text, title=title)
        if verdict is not None and verdict not in VERDICTS:
            raise MemoryFault(f"verdict must be one of {', '.join(VERDICTS)}")
        if verdict in ("same", "addition", "pushback") and not target:
            raise MemoryFault(f"verdict '{verdict}' needs a target (the ID of the existing note)")

        with self._writing():
            if verdict is None:
                candidates = self.candidates(f"{title} {text}", type_)
                if candidates:
                    return {
                        "status": "check",
                        "candidates": candidates,
                        "explanation": "Something similar already exists. Compare and call remember again with "
                                  "verdict=new, same, addition or pushback (and target=<ID> except for new). "
                                  "In doubt between same and addition: choose addition.",
                    }
                verdict = "new"

            if verdict == "same" and type_ in WITHOUT_CERTAINTY:
                existing = self._get_visible(target)
                return {"status": "exists_already", "id": existing.id,
                        "explanation": f"{existing.id} already exists; use relate to link something to it"}
            if verdict == "same":
                return self._confirm_within_slot(target, source or self._default_source(origin),
                                                  explicit=origin == "user_explicit", by_remember=True)

            old = self._get_visible(target) if target else None
            if old and old.type != type_:
                raise MemoryFault(f"{target} is of type {old.type}, not {type_}")

            today = self.today()
            n = Note(
                id=self.counter.new(type_), type=type_, title=title, text=text, scope=scope,
                topics=topics, synonyms=list(synonyms or []), created=today,
            )
            if type_ not in WITHOUT_CERTAINTY:
                n.origin = origin
                n.certainty = certainty.start_value(origin, self.inst)
                n.last_confirmed = today
                n.sources = [self._source_id(source or self._default_source(origin))]
            for source_id in follows_from:
                self._get_visible(source_id)  # must exist
                n.relations.append({"kind": "follows_from", "target": source_id})
            if type_ == "insight":
                n.certainty = min(n.certainty, self._ceiling(follows_from))
            changed = [n]
            answer: dict = {"status": "new", "id": n.id, "certainty": n.certainty}

            if verdict == "addition":
                n.relations.append({"kind": "complements", "target": old.id})
                answer = {"status": "addition", "id": n.id, "complements": old.id, "certainty": n.certainty}

            elif verdict == "pushback":
                n.relations.append({"kind": "contradicts", "target": old.id})
                old.counter_evidence += 1
                strong = (self.effective(old) or 0) > float(self.inst["strong_threshold"])
                enough = old.counter_evidence >= int(self.inst["counter_evidence_threshold"])
                if strong and not enough and origin != "user_explicit":
                    n.status = "counter_evidence"
                    answer = {
                        "status": "counter_evidence", "id": n.id, "contradicts": old.id, "counter_evidence": old.counter_evidence,
                        "explanation": f"{old.id} is strong knowledge; this first counts as counter-evidence "
                                  f"({old.counter_evidence} of {self.inst['counter_evidence_threshold']}). Do not put it forward yet.",
                    }
                else:
                    n.status = "conflict"
                    old.status = "conflict"
                    answer = {
                        "status": "conflict", "id": n.id, "contradicts": old.id,
                        "old": {**self._short(old), "text": old.text}, "new": {**self._short(n), "text": n.text},
                        "explanation": "Put both versions to the user in plain words and ask which is right; "
                                  "then resolve_conflict(winner, loser).",
                    }
                self._save(old)
                changed.append(old)

            self._save(n)
            log.write(self.brain, "creation" if verdict == "new" else verdict, id=n.id, target=target,
                            origin=n.origin, certainty_after=n.certainty, by="claude")
            self._ready(f"vor: {verdict} {n.id}", changed)
            return answer

    # ------------------------------------------------------------ confirm

    def confirm(self, id_: str, source: str | None = None, *, explicit: bool = False) -> dict:
        with self._writing():
            return self._confirm_within_slot(id_, source, explicit=explicit)

    def _confirm_within_slot(self, id_: str, source: str | None, *, explicit: bool,
                              by_remember: bool = False) -> dict:
        n = self._get_visible(id_)
        if n.type in WITHOUT_CERTAINTY:
            raise MemoryFault(f"{n.id} is a {n.type}; that has no certainty")
        if n.status in ("superseded", "merged"):
            raise MemoryFault(f"{n.id} is {n.status} by {n.superseded_by}; confirm that note")
        if not explicit and not source:
            raise MemoryFault("give a source (independent confirmation), or explicit=true if the user confirms it themselves")
        before_ = n.certainty
        source_id = self._source_id(source) if source else None
        new_source = source_id is not None and source_id not in n.sources
        if not explicit and not new_source:
            return {"status": "already_counted", "id": n.id, "certainty": self.effective(n),
                    "explanation": "this source has already been counted; the same source counts once"}
        if new_source:
            n.certainty = certainty.confirm(n.certainty, self.inst)
            n.sources.append(source_id)
            n.confirmations += 1
        if explicit:
            n.certainty = certainty.confirm_explicit(n.certainty, self.inst)
        if n.type == "insight" and not explicit:
            # An insight is never more certain than the weakest note it follows from (spec §7).
            n.certainty = min(n.certainty, self._ceiling([r["target"] for r in n.relations if r.get("kind") == "follows_from"]))
        n.last_confirmed = self.today()
        restored = n.status == "archived"
        if restored:
            n.status = "active"
        self._save(n)
        log.write(self.brain, "restore" if restored else "confirm", id=n.id, source=source_id,
                        certainty_before=before_, certainty_after=n.certainty, by="claude")
        self._ready(f"vor: confirm {n.id}", [n])
        out = {"status": "confirmed", "id": n.id, "certainty_before": before_, "certainty_after": n.certainty}
        if by_remember:
            out["explanation"] = "same fact: existing note confirmed, no new one made"
        if restored:
            out["restored_out_archive"] = True
        return out

    # ------------------------------------------------------------ reading and searching

    def read(self, id_: str) -> dict:
        self.index.ensure_current()
        n = self._get_visible(id_)
        relations = []
        for r in self.index.relations_of(n.id):
            target = self.index.row(r["to_id"])
            if target and not self.visible(target["scope"], target["type"]):
                continue  # relations to invisible notes do not exist for this session
            relations.append({"kind": r["kind"], "id": r["to_id"], "title": target["title"] if target else None})
        for r in self.index.relations_to(n.id):
            source = self.index.row(r["from_id"])
            if source and not self.visible(source["scope"], source["type"]):
                continue
            relations.append({"kind": INVERSE_KIND.get(r["kind"], r["kind"]), "id": r["from_id"],
                             "title": source["title"] if source else None})
        log.write(self.brain, "read", id=n.id, by="claude")
        self.index.used([n.id], self.today())
        out = {**self._short(n), "scope": n.scope, "topics": n.topics, "text": n.text,
               "relations": relations}
        if n.certainty is not None:
            out.update(certainty_stored=n.certainty, origin=n.origin, confirmations=n.confirmations,
                       last_confirmed=n.last_confirmed.isoformat() if n.last_confirmed else None)
        if n.superseded_by:
            out["superseded_by"] = n.superseded_by
        return out

    def search(self, query: str, *, scope: str | None = None, min_certainty: float = 0.0, max_: int = 10,
             also_archive: bool = False) -> dict:
        if scope is not None and scope not in self._scope_items():
            raise MemoryFault(f"scope '{scope}' does not exist; choose from {', '.join(self._scope_items())}")
        max_ = max(1, min(int(max_), 25))
        self.index.ensure_current()
        hits = []
        for id_, _ in self.index.search(query, limit=100 if self.scopes is None else 1000):
            row = self.index.row(id_)
            if not row or row["status"] in ("superseded", "merged") or row["type"] == "source":
                continue  # sources are origin, not knowledge; you see them via read
            if not self.visible(row["scope"], row["type"]):
                continue
            if row["status"] == "archived" and not also_archive:
                continue
            if scope and row["scope"] != scope:
                continue
            eff = self.effective(row)
            if eff is not None and eff < min_certainty:
                continue
            hit = {"id": id_, "title": row["title"], "type": row["type"], "first_sentence": row["first_sentence"]}
            if eff is not None:
                hit["certainty"] = eff
            if row["status"] != "active":
                hit["status"] = row["status"]
            hits.append(hit)
            if len(hits) >= max_:
                break
        ids = [t["id"] for t in hits]
        log.write(self.brain, "search", query=query[:200], ids=ids, by="claude")
        self.index.used(ids, self.today())
        return {"status": "ok", "count": len(hits), "hits": hits}

    # ------------------------------------------------------------ relations and conflicts

    def relate(self, from_id: str, kind: str, to_id: str) -> dict:
        kinds = self.inst["relation_kinds"]
        if kind not in kinds:
            raise MemoryFault(f"unknown relation '{kind}'; choose from {', '.join(kinds)}")
        if from_id == to_id:
            raise MemoryFault("a note cannot have a relation with itself")
        with self._writing():
            a, b = self._get_visible(from_id), self._get_visible(to_id)
            if any(r.get("kind") == kind and r.get("target") == b.id for r in a.relations):
                return {"status": "existed_already", "from_id": a.id, "kind": kind, "to_id": b.id}
            a.relations.append({"kind": kind, "target": b.id})
            changed = [a]
            if kind == "contradicts":
                a.status = b.status = "conflict"
                self._save(b)
                changed.append(b)
            self._save(a)
            log.write(self.brain, "relate", id=a.id, kind=kind, target=b.id, by="claude")
            self._ready(f"vor: relateer {a.id} {kind} {b.id}", changed)
            return {"status": "related", "from_id": a.id, "kind": kind, "to_id": b.id}

    def conflicts(self, *, all_scopes: bool = False) -> dict:
        """Open pushback. `all_scopes=True` ignores the scope filter (only for the owner's index)."""
        self.index.ensure_current()
        pairs, seen = [], set()
        for row in self.index.all_notes(status="conflict"):
            for r in self.index.relations_of(row["id"]):
                if r["kind"] != "contradicts":
                    continue
                key = tuple(sorted((r["from_id"], r["to_id"])))
                another = self.index.row(r["to_id"])
                if key in seen or not another or another["status"] != "conflict":
                    continue
                if not all_scopes and not (self.visible(row["scope"], row["type"])
                                     and self.visible(another["scope"], another["type"])):
                    continue
                seen.add(key)
                pairs.append({
                    "new": {"id": row["id"], "title": row["title"], "first_sentence": row["first_sentence"]},
                    "old": {"id": another["id"], "title": another["title"], "first_sentence": another["first_sentence"]},
                })
        return {"status": "ok", "count": len(pairs), "conflicts": pairs}

    def resolve_conflict(self, winner: str, loser: str, text: str | None = None) -> dict:
        """Carry out the user's choice. Claude never decides this itself.

        Confirming counts for everything in the winning note. If the user says less (or something else)
        than the note, pass `text`: only what they said. The old text remains findable in git.
        """
        if text is not None and (not text.strip() or looks_secret(text)):
            raise MemoryFault("text is empty or seems to contain a secret")
        with self._writing():
            w, v = self._get_visible(winner), self._get_visible(loser)
            linked = any(r.get("kind") == "contradicts" and r.get("target") == v.id for r in w.relations) or any(
                r.get("kind") == "contradicts" and r.get("target") == w.id for r in v.relations
            )
            if not linked:
                raise MemoryFault(f"{w.id} and {v.id} do not contradict each other according to the memory")
            w.status = "active"
            if text is not None and text.strip() != w.text.strip():
                w.text = text.strip()
                w.title = (Note(id="", type=w.type, title="", text=w.text).first_sentence or w.text)[:120].strip()
            if w.certainty is not None:
                w.certainty = certainty.confirm_explicit(w.certainty, self.inst)
                w.last_confirmed = self.today()
            w.relations = [r for r in w.relations if not (r.get("kind") == "contradicts" and r.get("target") == v.id)]
            w.relations.append({"kind": "replaces", "target": v.id})
            v.status = "superseded"
            v.superseded_by = w.id
            self._save(w)
            self._save(v)
            log.write(self.brain, "decision_conflict", id=w.id, target=v.id, certainty_after=w.certainty,
                            text_adjusted=True if text is not None and text.strip() else None,
                            by="user")
            self._ready(f"vor: resolve_conflict {w.id} over {v.id}", [w, v])
            return {"status": "resolved", "winner": w.id, "certainty": w.certainty, "superseded": v.id}

    def forget(self, ids: list[str], reason: str) -> dict:
        """Put notes in the archive because the user says so (for example test content). Never on own authority.

        Nothing is erased: the notes are in `archive/` and in git, and come back on a new confirmation.
        The journal and sources stay. An open conflict with a forgotten note is lifted.
        Notes that still refer to a forgotten note come back as `refer_still_to`: the user
        decides whether those may go too.
        """
        if not reason or not reason.strip():
            raise MemoryFault("reason is missing: note what the user said")
        if looks_secret(reason):
            raise MemoryFault("reason seems to contain a secret")
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise MemoryFault("no IDs given")
        with self._writing():
            notes = [self._get_visible(i) for i in ids]
            for n in notes:
                if n.type in ("journal", "source"):
                    raise MemoryFault(f"{n.id} is a {n.type}; that stays")
            drop = {n.id for n in notes}
            changed, already_drop = [], []
            for n in notes:
                if n.status == "archived":
                    already_drop.append(n.id)
                    continue
                n.status = "archived"
                self._save(n)
                changed.append(n)
                log.write(self.brain, "forget", id=n.id, reason=reason.strip()[:200], by="user")
            # All living notes (not forgotten): contradicts is only on one side, so look at both.
            alive = {}
            for row in self.index.all_notes():
                if row["status"] in ("active", "conflict") and row["id"] not in drop:
                    alive[row["id"]] = Note.read(Path(row["path"]))
            modified, referrers = set(), []
            for n in alive.values():
                to_drop = [r for r in n.relations if r.get("target") in drop]
                if any(r.get("kind") == "contradicts" for r in to_drop):
                    n.relations = [r for r in n.relations if not (r.get("kind") == "contradicts" and r.get("target") in drop)]
                    modified.add(n.id)
                if n.type != "journal" and any(r.get("kind") not in ("contradicts", "mentioned_in") for r in to_drop):
                    referrers.append({"id": n.id, "title": n.title})
            still_in_conflict = set()
            for n in alive.values():
                for r in n.relations:
                    if r.get("kind") == "contradicts" and r.get("target") in alive:
                        still_in_conflict.update({n.id, r["target"]})
            for n in alive.values():
                if n.status == "conflict" and n.id not in still_in_conflict:
                    n.status = "active"
                    modified.add(n.id)
            for i in sorted(modified):
                self._save(alive[i])
                changed.append(alive[i])
            if changed:
                self._ready(f"vor: forget {', '.join(sorted(drop))}", changed)
        out = {"status": "forgotten", "forgotten": sorted(drop - set(already_drop)), "already_archived": already_drop}
        if referrers:
            out["refer_still_to"] = referrers
        return out

    # ------------------------------------------------------------ journal

    def journal(self, action: str = "read", text: str | None = None, date_text: str | None = None) -> dict:
        if self.scopes is not None and self.profile is None:
            raise MemoryFault("the journal is not available in this session")
        try:
            day = date.fromisoformat(date_text) if date_text else self.today()
        except ValueError as e:
            raise MemoryFault("date must be YYYY-MM-DD") from e
        id_ = journal_id(day)
        # A restricted profile has its own journal outside the note folders: not in the index, so never a
        # hit for anyone else, and the owner's journal stays invisible.
        own = self.scopes is not None
        dir_ = self.brain / "profiles" / self.profile / "journal" if own else self.brain / "journal"
        path = dir_ / f"{id_}.md"
        if action == "read":
            if not path.exists():
                return {"status": "empty", "id": id_, "text": ""}
            if own:
                return {"status": "ok", "id": id_, "text": path.read_text(encoding="utf-8").strip(), "relations": []}
            n = Note.read(path)
            log.write(self.brain, "read", id=id_, by="claude")
            return {"status": "ok", "id": id_, "text": n.text,
                    "relations": [{"kind": r["kind"], "id": r["target"]} for r in n.relations]}
        if action != "write":
            raise MemoryFault("action must be 'read' or 'write'")
        if not text or not text.strip():
            raise MemoryFault("text is empty")
        if looks_secret(text):
            raise MemoryFault("this seems to contain a password, token or key; Vör never stores that")
        if day > self.today():
            raise MemoryFault("the journal is not about the future")
        if own:
            with self._writing():
                dir_.mkdir(parents=True, exist_ok=True)
                old = path.read_text(encoding="utf-8") if path.exists() else f"# Journal {day.isoformat()}\n"
                time = f"{log.now():%H:%M} " if day == self.today() else ""
                path.write_text(f"{old.rstrip()}\n- {time}{text.strip()}\n", encoding="utf-8")
                log.write(self.brain, "journal", id=id_, profile=self.profile, by="claude")
                if self.commit_on:
                    git_brain.commit(self.brain, f"vor: journal {self.profile} {id_}")
            return {"status": "updated", "id": id_}
        with self._writing():
            if path.exists():
                n = Note.read(path)
            else:
                n = Note(id=id_, type="journal", title=f"Journal {day.isoformat()}", created=day)
            time = log.now().strftime("%H:%M") if day == self.today() else None
            line = f"- {time} {text.strip()}" if time else f"- {text.strip()}"
            n.text = (n.text.rstrip() + "\n" + line).strip()
            for found in dict.fromkeys(re.findall(r"\[\[([A-Z]-[\d-]+)\]\]", text)):
                if _ID.match(found) and not any(r.get("target") == found for r in n.relations):
                    n.relations.append({"kind": "about", "target": found})
            self._save(n)
            log.write(self.brain, "journal", id=id_, by="claude")
            self._ready(f"vor: journal {id_}", [n])
            return {"status": "updated", "id": id_}

    # ------------------------------------------------------------ maintenance

    def revert(self, commit: str, *, dry: bool = False) -> dict:
        """Revert one commit in the brain (new commit, history stays). Log and counter stay."""
        from .index_md import write_index_md

        with self._writing():
            try:
                topic = git_brain.revert_begin(self.brain, commit)
            except git_brain.GitError as e:
                raise MemoryFault(str(e)) from None
            if dry:
                git_brain.revert_abort(self.brain)
                return {"status": "dry", "commit": commit, "topic": topic}
            self.index.rebuild()
            log.write(self.brain, "revert", commit=commit, topic=topic, by="user")
            write_index_md(self)
            self.index.update_signature()
            if not git_brain.commit(self.brain, f"vor: revert {commit} ({topic})"):
                git_brain.revert_abort(self.brain)
                self.index.rebuild()
                raise MemoryFault(f"commit {commit} reverted nothing")
        return {"status": "reverted", "commit": commit, "topic": topic,
                "problems": self.index.problems}

    def rebuild(self) -> dict:
        with write_lock(self.brain / ".vor"):
            count = self.index.rebuild()
            from .index_md import write_index_md
            write_index_md(self)
            self.index.update_signature()
        return {"status": "ok", "notes": count, "problems": self.index.problems}


def new_brain_for_test(target: Path, repo: Path) -> Path:
    """Make an empty brain from brain-template (for tests and trial runs)."""
    shutil.copytree(repo / "brain-template", target, dirs_exist_ok=True)
    return target
