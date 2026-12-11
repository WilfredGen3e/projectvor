"""Afgeleide index in `.vor/index.db`: zoeken (FTS5, trigram), relaties en gebruik.

Markdown is de waarheid (spec §1). Deze database is altijd opnieuw op te bouwen met `herbouw()`;
`laatst_gebruikt` wordt daarbij teruggehaald uit het logboek.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path

from .notitie import Notitie, NotitieFout
from .slot import schrijfslot

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (sleutel TEXT PRIMARY KEY, waarde TEXT);
CREATE TABLE IF NOT EXISTS notities (
    id TEXT PRIMARY KEY, pad TEXT NOT NULL, type TEXT NOT NULL, titel TEXT, kader TEXT,
    status TEXT, zekerheid REAL, laatst_bevestigd TEXT, laatst_gebruikt TEXT, aangemaakt TEXT,
    eerste_zin TEXT
);
CREATE TABLE IF NOT EXISTS relaties (van TEXT, soort TEXT, naar TEXT, PRIMARY KEY (van, soort, naar));
CREATE INDEX IF NOT EXISTS relaties_naar ON relaties (naar);
CREATE VIRTUAL TABLE IF NOT EXISTS zoektekst USING fts5(
    id UNINDEXED, titel, tekst, extra, tokenize = 'trigram'
);
"""

# Mappen met notities (zie spec §3). inbox/ telt niet mee: dat is ruwe invoer.
NOTITIEMAPPEN = [
    "kennis", "voorkeuren", "inzichten", "beslissingen", "lessen",
    "mensen", "projecten", "dagboek", "bronnen", "archief",
]


def notitiebestanden(brain: Path):
    for map_ in NOTITIEMAPPEN:
        d = brain / map_
        if d.is_dir():
            yield from sorted(d.glob("*.md"))


def handtekening(brain: Path) -> str:
    """Goedkope vingerafdruk van alle notities; verandert bij elke wijziging, ook met de hand."""
    aantal, grootte, nieuwste = 0, 0, 0
    for map_ in NOTITIEMAPPEN:
        try:
            items = os.scandir(brain / map_)
        except FileNotFoundError:
            continue
        with items:
            for e in items:
                if e.name.endswith(".md") and e.is_file():
                    st = e.stat()
                    aantal += 1
                    grootte += st.st_size
                    nieuwste = max(nieuwste, st.st_mtime_ns)
    return f"{aantal}:{grootte}:{nieuwste}"


def _fts_vraag(vraag: str) -> str | None:
    """Maak een FTS5-zoekvraag: elk woord van 3+ tekens als losse term, met OR."""
    woorden = [w for w in re.findall(r"\w+", vraag.lower()) if len(w) >= 3]
    if not woorden:
        return None
    return " OR ".join('"' + w.replace('"', "") + '"' for w in dict.fromkeys(woorden))


class Index:
    def __init__(self, brain: Path):
        self.brain = brain
        self.db_pad = brain / ".vor" / "index.db"
        self.db_pad.parent.mkdir(parents=True, exist_ok=True)
        # Meerdere vor-mcp-processen delen deze database: wacht op elkaar in plaats van te falen.
        self.db = sqlite3.connect(self.db_pad, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.problemen: list[str] = []

    def sluit(self) -> None:
        self.db.close()

    # ------------------------------------------------------------ bijwerken

    def _meta(self, sleutel: str) -> str | None:
        rij = self.db.execute("SELECT waarde FROM meta WHERE sleutel = ?", (sleutel,)).fetchone()
        return rij["waarde"] if rij else None

    def _zet_meta(self, sleutel: str, waarde: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (sleutel, waarde))

    def is_actueel(self) -> bool:
        return self._meta("handtekening") == handtekening(self.brain)

    def zorg_actueel(self, *, onder_slot: bool = False) -> bool:
        """Herbouw als er notities zijn veranderd buiten vor-mcp om. Geeft True als er herbouwd is.

        Een schrijver in een ander proces werkt eerst de notities bij en zet daarna pas de handtekening;
        daartussen lijkt de index verouderd. Daarom herbouwt een lezer alleen onder het schrijfslot en
        kijkt na het wachten opnieuw. Wie het slot al heeft, geeft `onder_slot=True` mee.
        """
        if self.is_actueel():
            return False
        if onder_slot:
            self.herbouw()
            return True
        with schrijfslot(self.db_pad.parent):
            if self.is_actueel():
                return False
            self.herbouw()
            return True

    def _verwijder(self, id_: str) -> None:
        self.db.execute("DELETE FROM notities WHERE id = ?", (id_,))
        self.db.execute("DELETE FROM relaties WHERE van = ?", (id_,))
        self.db.execute("DELETE FROM zoektekst WHERE id = ?", (id_,))

    def _voeg_toe(self, n: Notitie) -> None:
        self._verwijder(n.id)
        self.db.execute(
            "INSERT INTO notities VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (n.id, str(n.pad), n.type, n.titel, n.kader, n.status, n.zekerheid,
             n.laatst_bevestigd.isoformat() if n.laatst_bevestigd else None,
             n.laatst_gebruikt.isoformat() if n.laatst_gebruikt else None,
             n.aangemaakt.isoformat() if n.aangemaakt else None, n.eerste_zin),
        )
        for r in n.relaties:
            if r.get("soort") and r.get("doel"):
                self.db.execute("INSERT OR IGNORE INTO relaties VALUES (?,?,?)", (n.id, r["soort"], r["doel"]))
        extra = " ".join(n.synoniemen + n.onderwerpen)
        self.db.execute("INSERT INTO zoektekst VALUES (?,?,?,?)", (n.id, n.titel, n.tekst, extra))

    def bij(self, n: Notitie) -> None:
        """Werk één notitie bij na een schrijfactie van vor-mcp."""
        oud_gebruik = self.db.execute("SELECT laatst_gebruikt FROM notities WHERE id = ?", (n.id,)).fetchone()
        self._voeg_toe(n)
        if oud_gebruik and oud_gebruik["laatst_gebruikt"]:
            self._gebruik_max(n.id, oud_gebruik["laatst_gebruikt"])
        self.db.commit()  # handtekening volgt in bij_handtekening(), één keer per schrijfactie

    def bij_handtekening(self) -> None:
        self._zet_meta("handtekening", handtekening(self.brain))
        self.db.commit()

    def herbouw(self) -> int:
        """Bouw de hele index opnieuw op uit de markdownbestanden en het logboek."""
        self.problemen = []
        self.db.execute("DELETE FROM notities")
        self.db.execute("DELETE FROM relaties")
        self.db.execute("DELETE FROM zoektekst")
        gezien: dict[str, Path] = {}
        aantal = 0
        for pad in notitiebestanden(self.brain):
            try:
                n = Notitie.lees(pad)
            except (NotitieFout, ValueError) as e:
                self.problemen.append(str(e))
                continue
            if n.id in gezien:
                self.problemen.append(f"{n.id} staat dubbel: {gezien[n.id].name} en {pad.name}")
                continue
            gezien[n.id] = pad
            self._voeg_toe(n)
            aantal += 1
        for id_, dag in self._gebruik_uit_logboek().items():
            self._gebruik_max(id_, dag)
        self._zet_meta("handtekening", handtekening(self.brain))
        self.db.commit()
        return aantal

    # ------------------------------------------------------------ gebruik

    def _gebruik_uit_logboek(self) -> dict[str, str]:
        uit: dict[str, str] = {}
        logmap = self.brain / ".vor" / "log"
        if not logmap.is_dir():
            return uit
        for bestand in sorted(logmap.glob("*.jsonl")):
            for regel in bestand.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(regel)
                except json.JSONDecodeError:
                    continue
                dag = str(r.get("t", ""))[:10]
                ids = [r["id"]] if r.get("actie") == "lees" and r.get("id") else []
                if r.get("actie") == "zoek":
                    ids = list(r.get("ids") or [])
                for id_ in ids:
                    if dag > uit.get(id_, ""):
                        uit[id_] = dag
        return uit

    def _gebruik_max(self, id_: str, dag: str) -> None:
        self.db.execute(
            "UPDATE notities SET laatst_gebruikt = ? WHERE id = ? AND (laatst_gebruikt IS NULL OR laatst_gebruikt < ?)",
            (dag, id_, dag),
        )

    def gebruikt(self, ids: list[str], dag: date) -> None:
        for id_ in ids:
            self._gebruik_max(id_, dag.isoformat())
        self.db.commit()

    # ------------------------------------------------------------ opvragen

    def pad(self, id_: str) -> Path | None:
        rij = self.db.execute("SELECT pad FROM notities WHERE id = ?", (id_,)).fetchone()
        return Path(rij["pad"]) if rij else None

    def rij(self, id_: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM notities WHERE id = ?", (id_,)).fetchone()

    def zoek(self, vraag: str, *, limiet: int = 50) -> list[tuple[str, float]]:
        """Geef (id, rang) terug, beste eerst. Rang is bm25 (lager = beter)."""
        fts = _fts_vraag(vraag)
        if fts:
            rijen = self.db.execute(
                "SELECT id, bm25(zoektekst, 0, 5.0, 1.0, 3.0) AS rang FROM zoektekst WHERE zoektekst MATCH ? "
                "ORDER BY rang LIMIT ?",
                (fts, limiet),
            ).fetchall()
            return [(r["id"], r["rang"]) for r in rijen]
        # Te korte woorden voor trigram: eenvoudig LIKE op de titel.
        patroon = f"%{vraag.strip()}%"
        rijen = self.db.execute(
            "SELECT id FROM zoektekst WHERE titel LIKE ? OR extra LIKE ? LIMIT ?", (patroon, patroon, limiet)
        ).fetchall()
        return [(r["id"], 0.0) for r in rijen]

    def relaties_van(self, id_: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM relaties WHERE van = ?", (id_,)).fetchall()

    def relaties_naar(self, id_: str) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM relaties WHERE naar = ?", (id_,)).fetchall()

    def alle(self, **filters) -> list[sqlite3.Row]:
        sql, waarden = "SELECT * FROM notities", []
        if filters:
            sql += " WHERE " + " AND ".join(f"{k} = ?" for k in filters)
            waarden = list(filters.values())
        return self.db.execute(sql + " ORDER BY id", waarden).fetchall()

    def bron_met_titel(self, titel: str) -> str | None:
        rij = self.db.execute(
            "SELECT id FROM notities WHERE type = 'bron' AND lower(titel) = lower(?)", (titel,)
        ).fetchone()
        return rij["id"] if rij else None
