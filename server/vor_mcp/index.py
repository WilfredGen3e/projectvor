"""Derived index in `.vor/index.db`: search (FTS5, trigram), relations and usage.

Markdown is the truth (spec §1). This database can always be rebuilt with `rebuild()`;
`last_used` is recovered from the log in the process.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path

from .note import Note, NoteError
from .lock import write_lock

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY, path TEXT NOT NULL, type TEXT NOT NULL, title TEXT, scope TEXT,
    status TEXT, certainty REAL, last_confirmed TEXT, last_used TEXT, created TEXT,
    first_sentence TEXT
);
CREATE TABLE IF NOT EXISTS relations (from_id TEXT, kind TEXT, to_id TEXT, PRIMARY KEY (from_id, kind, to_id));
CREATE INDEX IF NOT EXISTS relations_to ON relations (to_id);
CREATE VIRTUAL TABLE IF NOT EXISTS searchtext USING fts5(
    id UNINDEXED, title, text, extra, tokenize = 'trigram'
);
"""

# Folders with notes (see spec §3). inbox/ does not count: that is raw input.
NOTE_DIRS = [
    "knowledge", "preferences", "insights", "decisions", "lessons",
    "people", "projects", "journal", "sources", "archive",
]


def note_files(brain: Path):
    for dir_ in NOTE_DIRS:
        d = brain / dir_
        if d.is_dir():
            yield from sorted(d.glob("*.md"))


def signature(brain: Path) -> str:
    """Cheap fingerprint of all notes; changes with every change, also by hand."""
    count, size, newest = 0, 0, 0
    for dir_ in NOTE_DIRS:
        try:
            items = os.scandir(brain / dir_)
        except FileNotFoundError:
            continue
        with items:
            for e in items:
                if e.name.endswith(".md") and e.is_file():
                    st = e.stat()
                    count += 1
                    size += st.st_size
                    newest = max(newest, st.st_mtime_ns)
    return f"{count}:{size}:{newest}"


def _fts_query(query: str) -> str | None:
    """Make an FTS5 search query: every word of 3+ characters as a separate term, with OR."""
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) >= 3]
    if not words:
        return None
    return " OR ".join('"' + w.replace('"', "") + '"' for w in dict.fromkeys(words))


class Index:
    def __init__(self, brain: Path):
        self.brain = brain
        self.db_path = brain / ".vor" / "index.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Several vor-mcp processes share this database: wait for each other instead of failing.
        # The MCP server runs tool calls on worker threads; it serialises them itself (server.py).
        self.db = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.problems: list[str] = []

    def close(self) -> None:
        self.db.close()

    # ------------------------------------------------------------ updating

    def _meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def is_current(self) -> bool:
        return self._meta("signature") == signature(self.brain)

    def ensure_current(self, *, under_lock: bool = False) -> bool:
        """Rebuild if notes have changed outside vor-mcp. Returns True if it was rebuilt.

        A writer in another process first updates the notes and only then sets the signature;
        in between the index looks outdated. So a reader only rebuilds under the write lock and
        looks again after waiting. Whoever already holds the lock passes `under_lock=True`.
        """
        if self.is_current():
            return False
        if under_lock:
            self.rebuild()
            return True
        with write_lock(self.db_path.parent):
            if self.is_current():
                return False
            self.rebuild()
            return True

    def _remove(self, id_: str) -> None:
        self.db.execute("DELETE FROM notes WHERE id = ?", (id_,))
        self.db.execute("DELETE FROM relations WHERE from_id = ?", (id_,))
        self.db.execute("DELETE FROM searchtext WHERE id = ?", (id_,))

    def _add(self, n: Note) -> None:
        self._remove(n.id)
        self.db.execute(
            "INSERT INTO notes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (n.id, str(n.path), n.type, n.title, n.scope, n.status, n.certainty,
             n.last_confirmed.isoformat() if n.last_confirmed else None,
             n.last_used.isoformat() if n.last_used else None,
             n.created.isoformat() if n.created else None, n.first_sentence),
        )
        for r in n.relations:
            if r.get("kind") and r.get("target"):
                self.db.execute("INSERT OR IGNORE INTO relations VALUES (?,?,?)", (n.id, r["kind"], r["target"]))
        extra = " ".join(n.synonyms + n.topics)
        self.db.execute("INSERT INTO searchtext VALUES (?,?,?,?)", (n.id, n.title, n.text, extra))

    def update_note(self, n: Note) -> None:
        """Update one note after a write action by vor-mcp."""
        old_usage = self.db.execute("SELECT last_used FROM notes WHERE id = ?", (n.id,)).fetchone()
        self._add(n)
        if old_usage and old_usage["last_used"]:
            self._usage_max(n.id, old_usage["last_used"])
        self.db.commit()  # the signature follows in update_signature(), once per write action

    def update_signature(self) -> None:
        self._set_meta("signature", signature(self.brain))
        self.db.commit()

    def rebuild(self) -> int:
        """Rebuild the whole index from the markdown files and the log."""
        self.problems = []
        self.db.execute("DELETE FROM notes")
        self.db.execute("DELETE FROM relations")
        self.db.execute("DELETE FROM searchtext")
        seen: dict[str, Path] = {}
        count = 0
        for path in note_files(self.brain):
            try:
                n = Note.read(path)
            except (NoteError, ValueError) as e:
                self.problems.append(str(e))
                continue
            if n.id in seen:
                self.problems.append(f"{n.id} appears twice: {seen[n.id].name} and {path.name}")
                continue
            seen[n.id] = path
            self._add(n)
            count += 1
        for id_, day in self._usage_from_log().items():
            self._usage_max(id_, day)
        self._set_meta("signature", signature(self.brain))
        self.db.commit()
        return count

    # ------------------------------------------------------------ usage

    def _usage_from_log(self) -> dict[str, str]:
        out: dict[str, str] = {}
        log_dir = self.brain / ".vor" / "log"
        if not log_dir.is_dir():
            return out
        for file in sorted(log_dir.glob("*.jsonl")):
            for line in file.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                day = str(r.get("t", ""))[:10]
                ids = [r["id"]] if r.get("action") == "read" and r.get("id") else []
                if r.get("action") == "search":
                    ids = list(r.get("ids") or [])
                for id_ in ids:
                    if day > out.get(id_, ""):
                        out[id_] = day
        return out

    def _usage_max(self, id_: str, day: str) -> None:
        self.db.execute(
            "UPDATE notes SET last_used = ? WHERE id = ? AND (last_used IS NULL OR last_used < ?)",
            (day, id_, day),
        )

    def used(self, ids: list[str], day: date) -> None:
        for id_ in ids:
            self._usage_max(id_, day.isoformat())
        self.db.commit()

    # ------------------------------------------------------------ querying

    def path(self, id_: str) -> Path | None:
        row = self.db.execute("SELECT path FROM notes WHERE id = ?", (id_,)).fetchone()
        return Path(row["path"]) if row else None

    def row(self, id_: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM notes WHERE id = ?", (id_,)).fetchone()

    def search(self, query: str, *, limit: int = 50) -> list[tuple[str, float]]:
        """Return (id, rank), best first. Rank is bm25 (lower = better)."""
        fts = _fts_query(query)
        if fts:
            rows = self.db.execute(
                "SELECT id, bm25(searchtext, 0, 5.0, 1.0, 3.0) AS rank FROM searchtext WHERE searchtext MATCH ? "
                "ORDER BY rank LIMIT ?",
                (fts, limit),
            ).fetchall()
            return [(r["id"], r["rank"]) for r in rows]
        # Words too short for trigram: simple LIKE on the title.
        pattern = f"%{query.strip()}%"
        rows = self.db.execute(
            "SELECT id FROM searchtext WHERE title LIKE ? OR extra LIKE ? LIMIT ?", (pattern, pattern, limit)
        ).fetchall()
        return [(r["id"], 0.0) for r in rows]

    def relations_of(self, id_: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM relations WHERE from_id = ?", (id_,)).fetchall()

    def relations_to(self, id_: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM relations WHERE to_id = ?", (id_,)).fetchall()

    def all_notes(self, **filters) -> list[sqlite3.Row]:
        sql, values = "SELECT * FROM notes", []
        if filters:
            sql += " WHERE " + " AND ".join(f"{k} = ?" for k in filters)
            values = list(filters.values())
        return self.db.execute(sql + " ORDER BY id", values).fetchall()

    def source_with_title(self, title: str) -> str | None:
        row = self.db.execute(
            "SELECT id FROM notes WHERE type = 'source' AND lower(title) = lower(?)", (title,)
        ).fetchone()
        return row["id"] if row else None
