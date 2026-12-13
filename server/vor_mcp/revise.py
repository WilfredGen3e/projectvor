"""Changing what is already noted: the user's own update, and their choice between two versions.

A mixin of `Memory`; it uses the helpers there.
"""

from __future__ import annotations

from . import certainty, log
from .note import WITHOUT_CERTAINTY, short_title


class Revising:
    def _update_locked(self, target: str, *, text: str, title: str, type_: str, origin: str, scope: str,
                       topics: list[str], synonyms: list[str], source: str | None) -> dict:
        """Rewrite a note: one subject stays one note, with the same ID. Only on the user's own word."""
        from .memory import MemoryFault

        n = self._get_visible(target)
        if n.type != type_:
            raise MemoryFault(f"{n.id} is of type {n.type}, not {type_}")
        if type_ not in WITHOUT_CERTAINTY and not origin.startswith("user"):
            raise MemoryFault("only what the user says can rewrite a note; use verdict=pushback or addition")
        if n.status not in ("active", "counter_evidence"):
            raise MemoryFault(f"{n.id} is {n.status}; " + ("resolve the conflict first" if n.status == "conflict"
                                                           else "update the note that replaced it"))
        n.text, n.title, n.scope, n.status = text, title, scope, "active"
        n.topics = topics or n.topics
        n.synonyms = list(dict.fromkeys([*n.synonyms, *synonyms]))
        if type_ not in WITHOUT_CERTAINTY:
            start = certainty.start_value(origin, self.inst)
            n.certainty = max(n.certainty or 0, start)
            n.origin = origin
            n.counter_evidence = 0
            n.last_confirmed = self.today()
            source_id = self._source_id(source or self._default_source(origin))
            n.sources = list(dict.fromkeys([*n.sources, source_id]))
        self._save(n)
        log.write(self.brain, "update", id=n.id, origin=origin, certainty_after=n.certainty, by="claude")
        self._ready(f"vor: update {n.id}", [n])
        return {"status": "updated", "id": n.id, "certainty": n.certainty}

    def resolve_conflict(self, winner: str, loser: str, text: str | None = None) -> dict:
        """Carry out the user's choice. Claude never decides this itself.

        Confirming counts for everything in the winning note. If the user says less (or something else)
        than the note, pass `text`: only what they said. The old text remains findable in git.
        """
        from .memory import MemoryFault, looks_secret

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
                w.title = short_title(w.text)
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
