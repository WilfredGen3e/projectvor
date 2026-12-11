"""Onderhoud en slaapfase (spec §9): inbox, dubbelen, samenvoegen, archiveren, gebruik terugschrijven.

Het rekenwerk gebeurt hier, zonder model. Wat een oordeel vraagt (inbox verwerken, dubbelen samenvoegen of
niet) komt in een werklijst voor de archivaris, die het met de tools afhandelt.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from . import git_brain, log, certainty
from .memory import Memory, MemoryFault, similarity, looks_secret
from .note import WITHOUT_CERTAINTY, Note

ACTIVE_STATUSES = ("active", "conflict", "counter_evidence")


# ---------------------------------------------------------------- inbox


def inbox_write(g: Memory, text: str, *, source: str = "telegram") -> dict:
    """Snel iets vastleggen zonder te ordenen; de slaapfase verwerkt het."""
    text = (text or "").strip()
    if not text:
        raise MemoryFault("tekst is leeg")
    if looks_secret(text):
        raise MemoryFault("dit lijkt een wachtwoord, token of sleutel te bevatten; dat slaat Vör nooit op")
    inbox = g.brain / "inbox"
    with g._writing():
        now = log.now()
        basis = f"{now:%Y%m%d-%H%M%S}"
        path, i = inbox / f"{basis}.md", 1
        while path.exists():
            path, i = inbox / f"{basis}-{i}.md", i + 1
        inbox.mkdir(exist_ok=True)
        origin = f"profiel: {g.profile or 'unknown'}\nkaders: {','.join(sorted(g.scopes))}\n" if g.scopes is not None else ""
        path.write_text(f"---\nontvangen: {now.isoformat(timespec='seconds')}\nbron: {source}\n{origin}---\n{text}\n",
                       encoding="utf-8")
        log.write(g.brain, "inbox", file=path.name, by="claude")
        if g.commit_on:
            git_brain.commit(g.brain, f"vor: inbox {path.name}")
    return {"status": "in_inbox", "file": path.name, "explanation": "wordt vannacht verwerkt"}


def _inbox_parts(path: Path) -> tuple[dict, str]:
    """Kop (alleen de regels die code schreef) en tekst. Wat in de tekst op een kop lijkt, telt niet."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", text, re.DOTALL)
    if not m:
        return {}, text.strip()
    return dict(r.split(": ", 1) for r in m.group(1).splitlines() if ": " in r), m.group(2).strip()


def inbox_items(g: Memory) -> list[dict]:
    out = []
    for path in sorted((g.brain / "inbox").glob("*.md")):
        header, text = _inbox_parts(path)
        item = {"file": path.name, "text": text}
        if "scopes" in header:      # van een beperkt profiel: alleen in deze kaders vastleggen
            item.update(profile=header.get("profile"), scopes=[k for k in header["scopes"].split(",") if k])
        out.append(item)
    return out


def inbox_processed(g: Memory, file: str, ids: list[str] | None = None) -> dict:
    """Markeer een inboxbericht als verwerkt: het gaat naar inbox/verwerkt/JJJJ-MM/ (niets wordt gewist)."""
    if "/" in file or "\\" in file or not file.endswith(".md"):
        raise MemoryFault("ongeldige bestandsnaam")
    source = g.brain / "inbox" / file
    if not source.exists():
        raise MemoryFault(f"{file} staat niet in de inbox")
    header, _ = _inbox_parts(source)
    if "scopes" in header:
        may = set(header["scopes"].split(","))
        for id_ in ids or []:
            row = g.index.row(id_)
            if row is not None and row["scope"] not in may:
                raise MemoryFault(f"{id_} staat in kader {row['scope']}; dit bericht komt van een profiel dat alleen "
                                   f"{', '.join(sorted(may))} mag. Verplaats of vergeet die notitie eerst.")
    with g._writing():
        target_dir = g.brain / "inbox" / "processed" / f"{g.today():%Y-%m}"
        target_dir.mkdir(parents=True, exist_ok=True)
        source.rename(target_dir / file)
        log.write(g.brain, "inbox_processed", file=file, ids=ids or None, by="archivist")
        if g.commit_on:
            git_brain.commit(g.brain, f"vor: inbox verwerkt {file}")
    return {"status": "processed", "file": file}


# ---------------------------------------------------------------- dubbelen en samenvoegen


def duplicates(g: Memory, *, threshold: float | None = None, max_: int = 20) -> list[dict]:
    """Paren van hetzelfde type die sterk op elkaar lijken. Claude beslist of ze echt hetzelfde zijn."""
    threshold = float(threshold if threshold is not None else g.inst.get("duplicate_threshold", 0.6))
    rows = [r for r in g.index.all_notes() if r["status"] in ACTIVE_STATUSES and r["type"] != "journal"]
    texts = {r["id"]: Note.read(Path(r["path"])) for r in rows}
    pairs, seen = [], set()
    for r in rows:
        a = texts[r["id"]]
        for id_, _ in g.index.search(f"{a.title} {a.text}", limit=10):
            if id_ == a.id or id_ not in texts:
                continue
            b = texts[id_]
            key = tuple(sorted((a.id, b.id)))
            if b.type != a.type or key in seen:
                continue
            seen.add(key)
            score = similarity(f"{a.title} {a.text}", f"{b.title} {b.text}")
            if score >= threshold:
                old, new = sorted((a, b), key=lambda n: n.id)
                pairs.append({"keep": old.id, "title_keep": old.title, "drop": new.id,
                              "title_drop": new.title, "similarity": score})
    pairs.sort(key=lambda p: p["similarity"], reverse=True)
    return pairs[:max_]


def add_together(g: Memory, keep: str, drop: str) -> dict:
    """Voeg twee notities over hetzelfde samen. Het oudste ID blijft (spec §4)."""
    if keep == drop:
        raise MemoryFault("kies twee verschillende notities")
    with g._writing():
        a, b = g._get(keep), g._get(drop)
        if a.type != b.type:
            raise MemoryFault(f"{a.id} en {b.id} zijn niet van hetzelfde type")
        if a.id > b.id:
            a, b = b, a  # oudste blijft
        if b.text.strip() and b.text.strip() not in a.text:
            a.text = f"{a.text.rstrip()}\n\n{b.text.strip()}"
        for field in ("topics", "synonyms"):
            setattr(a, field, list(dict.fromkeys(getattr(a, field) + getattr(b, field))))
        new_sources = [x for x in b.sources if x not in a.sources]
        a.sources += new_sources
        if a.certainty is not None:
            for _ in new_sources:
                a.certainty = certainty.confirm(a.certainty, g.inst)
            a.certainty = max(a.certainty, b.certainty or 0)
            a.confirmations += b.confirmations + len(new_sources)
            a.last_confirmed = max(x for x in (a.last_confirmed, b.last_confirmed) if x)
        for r in b.relations:
            if r.get("target") != a.id and r not in a.relations:
                a.relations.append(r)
        b.status = "merged"
        b.superseded_by = a.id
        g._save(a)
        g._save(b)
        # Relaties van andere notities naar het verdwenen ID omzetten.
        changed = [a, b]
        for row in g.index.relations_to(b.id):
            if row["from_id"] in (a.id, b.id):
                continue
            n = g._get(row["from_id"])
            for r in n.relations:
                if r.get("target") == b.id:
                    r["target"] = a.id
            g._save(n)
            changed.append(n)
        log.write(g.brain, "merge", id=a.id, target=b.id, certainty_after=a.certainty, by="archivist")
        g._ready(f"vor: samenvoeg {b.id} in {a.id}", changed)
    return {"status": "merged", "keep": a.id, "drop": b.id, "certainty": a.certainty}


# ---------------------------------------------------------------- archiveren en gebruik


def _day(value) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) and value else value


def archive(g: Memory) -> list[str]:
    """Archiveer wat vervaagd én lang ongebruikt is. Binnen het schrijfslot aanroepen."""
    archived = []
    for row in g.index.all_notes(status="active"):
        if row["type"] in WITHOUT_CERTAINTY or row["certainty"] is None:
            continue
        last = _day(row["last_used"]) or _day(row["created"]) or g.today()
        if certainty.must_to_archive(g.effective(row), last, g.inst, g.today()):
            n = Note.read(Path(row["path"]))
            n.status = "archived"
            g._save(n)
            g.index.update_note(n)
            log.write(g.brain, "archive", id=n.id, certainty_after=g.effective(n), by="sleep_phase")
            archived.append(n.id)
    return archived


def usage_write_back(g: Memory) -> int:
    """Zet `laatst_gebruikt` uit index/logboek in de frontmatter (één keer per nacht, niet bij elke lees)."""
    count = 0
    for row in g.index.all_notes():
        if not row["last_used"]:
            continue
        n = Note.read(Path(row["path"]))
        new = _day(row["last_used"])
        if n.last_used is None or new > n.last_used:
            n.last_used = new
            g._save(n)
            g.index.update_note(n)
            count += 1
    return count


# ---------------------------------------------------------------- slaapfase


def status_path(g: Memory) -> Path:
    return g.brain / ".vor" / "sleep-phase.json"


def sleep_phase(g: Memory) -> dict:
    """Het deterministische deel van de nacht. Geeft een werklijst voor de archivaris terug."""
    begin = datetime.now().astimezone()
    with g._writing():
        g.index.rebuild()
        updated = usage_write_back(g)
        archived = archive(g)
        from .index_md import write_index_md

        write_index_md(g)
        g.index.update_signature()
        log.write(g.brain, "sleep_phase", archived=len(archived), usage=updated, by="sleep_phase")
        if g.commit_on:
            git_brain.commit(g.brain, f"vor: slaapfase {g.today().isoformat()}")
    work = {
        "inbox": inbox_items(g),
        "duplicates": duplicates(g),
        "conflicts": g.conflicts()["conflicts"],
    }
    report = {
        "date": g.today().isoformat(),
        "begin": begin.isoformat(timespec="seconds"),
        "end": datetime.now().astimezone().isoformat(timespec="seconds"),
        "archived": archived,
        "usage_updated": updated,
        "work": {k: len(v) for k, v in work.items()},
        "problems": g.index.problems,
    }
    status_path(g).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**report, "worklist": work}


def last_sleep_phase(brain: Path) -> dict | None:
    path = brain / ".vor" / "sleep-phase.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
