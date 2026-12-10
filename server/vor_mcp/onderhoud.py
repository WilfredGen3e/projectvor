"""Onderhoud en slaapfase (spec §9): inbox, dubbelen, samenvoegen, archiveren, gebruik terugschrijven.

Het rekenwerk gebeurt hier, zonder model. Wat een oordeel vraagt (inbox verwerken, dubbelen samenvoegen of
niet) komt in een werklijst voor de archivaris, die het met de tools afhandelt.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

from . import git_brain, logboek, zekerheid
from .geheugen import Geheugen, GeheugenFout, gelijkenis, lijkt_geheim
from .notitie import ZONDER_ZEKERHEID, Notitie

ACTIEVE_STATUS = ("actief", "conflict", "tegenbewijs")


# ---------------------------------------------------------------- inbox


def inbox_schrijf(g: Geheugen, tekst: str, *, bron: str = "telegram") -> dict:
    """Snel iets vastleggen zonder te ordenen; de slaapfase verwerkt het."""
    tekst = (tekst or "").strip()
    if not tekst:
        raise GeheugenFout("tekst is leeg")
    if lijkt_geheim(tekst):
        raise GeheugenFout("dit lijkt een wachtwoord, token of sleutel te bevatten; dat slaat Vör nooit op")
    inbox = g.brain / "inbox"
    with g._schrijven():
        nu = logboek.nu()
        basis = f"{nu:%Y%m%d-%H%M%S}"
        pad, i = inbox / f"{basis}.md", 1
        while pad.exists():
            pad, i = inbox / f"{basis}-{i}.md", i + 1
        inbox.mkdir(exist_ok=True)
        herkomst = f"profiel: {g.profiel or 'onbekend'}\nkaders: {','.join(sorted(g.kaders))}\n" if g.kaders is not None else ""
        pad.write_text(f"---\nontvangen: {nu.isoformat(timespec='seconds')}\nbron: {bron}\n{herkomst}---\n{tekst}\n",
                       encoding="utf-8")
        logboek.schrijf(g.brain, "inbox", bestand=pad.name, door="claude")
        if g.commit_aan:
            git_brain.commit(g.brain, f"vor: inbox {pad.name}")
    return {"status": "in_inbox", "bestand": pad.name, "uitleg": "wordt vannacht verwerkt"}


def _inbox_delen(pad: Path) -> tuple[dict, str]:
    """Kop (alleen de regels die code schreef) en tekst. Wat in de tekst op een kop lijkt, telt niet."""
    tekst = pad.read_text(encoding="utf-8")
    m = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", tekst, re.DOTALL)
    if not m:
        return {}, tekst.strip()
    return dict(r.split(": ", 1) for r in m.group(1).splitlines() if ": " in r), m.group(2).strip()


def inbox_lijst(g: Geheugen) -> list[dict]:
    uit = []
    for pad in sorted((g.brain / "inbox").glob("*.md")):
        kop, tekst = _inbox_delen(pad)
        item = {"bestand": pad.name, "tekst": tekst}
        if "kaders" in kop:      # van een beperkt profiel: alleen in deze kaders vastleggen
            item.update(profiel=kop.get("profiel"), kaders=[k for k in kop["kaders"].split(",") if k])
        uit.append(item)
    return uit


def inbox_verwerkt(g: Geheugen, bestand: str, ids: list[str] | None = None) -> dict:
    """Markeer een inboxbericht als verwerkt: het gaat naar inbox/verwerkt/JJJJ-MM/ (niets wordt gewist)."""
    if "/" in bestand or "\\" in bestand or not bestand.endswith(".md"):
        raise GeheugenFout("ongeldige bestandsnaam")
    bron = g.brain / "inbox" / bestand
    if not bron.exists():
        raise GeheugenFout(f"{bestand} staat niet in de inbox")
    kop, _ = _inbox_delen(bron)
    if "kaders" in kop:
        mag = set(kop["kaders"].split(","))
        for id_ in ids or []:
            rij = g.index.rij(id_)
            if rij is not None and rij["kader"] not in mag:
                raise GeheugenFout(f"{id_} staat in kader {rij['kader']}; dit bericht komt van een profiel dat alleen "
                                   f"{', '.join(sorted(mag))} mag. Verplaats of vergeet die notitie eerst.")
    with g._schrijven():
        doelmap = g.brain / "inbox" / "verwerkt" / f"{g.vandaag():%Y-%m}"
        doelmap.mkdir(parents=True, exist_ok=True)
        bron.rename(doelmap / bestand)
        logboek.schrijf(g.brain, "inbox_verwerkt", bestand=bestand, ids=ids or None, door="archivaris")
        if g.commit_aan:
            git_brain.commit(g.brain, f"vor: inbox verwerkt {bestand}")
    return {"status": "verwerkt", "bestand": bestand}


# ---------------------------------------------------------------- dubbelen en samenvoegen


def dubbelen(g: Geheugen, *, drempel: float | None = None, max_: int = 20) -> list[dict]:
    """Paren van hetzelfde type die sterk op elkaar lijken. Claude beslist of ze echt hetzelfde zijn."""
    drempel = float(drempel if drempel is not None else g.inst.get("dubbel_drempel", 0.6))
    rijen = [r for r in g.index.alle() if r["status"] in ACTIEVE_STATUS and r["type"] != "dagboek"]
    teksten = {r["id"]: Notitie.lees(Path(r["pad"])) for r in rijen}
    paren, gezien = [], set()
    for r in rijen:
        a = teksten[r["id"]]
        for id_, _ in g.index.zoek(f"{a.titel} {a.tekst}", limiet=10):
            if id_ == a.id or id_ not in teksten:
                continue
            b = teksten[id_]
            sleutel = tuple(sorted((a.id, b.id)))
            if b.type != a.type or sleutel in gezien:
                continue
            gezien.add(sleutel)
            score = gelijkenis(f"{a.titel} {a.tekst}", f"{b.titel} {b.tekst}")
            if score >= drempel:
                oud, nieuw = sorted((a, b), key=lambda n: n.id)
                paren.append({"behoud": oud.id, "titel_behoud": oud.titel, "weg": nieuw.id,
                              "titel_weg": nieuw.titel, "gelijkenis": score})
    paren.sort(key=lambda p: p["gelijkenis"], reverse=True)
    return paren[:max_]


def voeg_samen(g: Geheugen, behoud: str, weg: str) -> dict:
    """Voeg twee notities over hetzelfde samen. Het oudste ID blijft (spec §4)."""
    if behoud == weg:
        raise GeheugenFout("kies twee verschillende notities")
    with g._schrijven():
        a, b = g._haal(behoud), g._haal(weg)
        if a.type != b.type:
            raise GeheugenFout(f"{a.id} en {b.id} zijn niet van hetzelfde type")
        if a.id > b.id:
            a, b = b, a  # oudste blijft
        if b.tekst.strip() and b.tekst.strip() not in a.tekst:
            a.tekst = f"{a.tekst.rstrip()}\n\n{b.tekst.strip()}"
        for veld in ("onderwerpen", "synoniemen"):
            setattr(a, veld, list(dict.fromkeys(getattr(a, veld) + getattr(b, veld))))
        nieuwe_bronnen = [x for x in b.bronnen if x not in a.bronnen]
        a.bronnen += nieuwe_bronnen
        if a.zekerheid is not None:
            for _ in nieuwe_bronnen:
                a.zekerheid = zekerheid.bevestig(a.zekerheid, g.inst)
            a.zekerheid = max(a.zekerheid, b.zekerheid or 0)
            a.bevestigingen += b.bevestigingen + len(nieuwe_bronnen)
            a.laatst_bevestigd = max(x for x in (a.laatst_bevestigd, b.laatst_bevestigd) if x)
        for r in b.relaties:
            if r.get("doel") != a.id and r not in a.relaties:
                a.relaties.append(r)
        b.status = "samengevoegd"
        b.vervangen_door = a.id
        g._opslaan(a)
        g._opslaan(b)
        # Relaties van andere notities naar het verdwenen ID omzetten.
        gewijzigd = [a, b]
        for rij in g.index.relaties_naar(b.id):
            if rij["van"] in (a.id, b.id):
                continue
            n = g._haal(rij["van"])
            for r in n.relaties:
                if r.get("doel") == b.id:
                    r["doel"] = a.id
            g._opslaan(n)
            gewijzigd.append(n)
        logboek.schrijf(g.brain, "samenvoeg", id=a.id, doel=b.id, zekerheid_na=a.zekerheid, door="archivaris")
        g._klaar(f"vor: samenvoeg {b.id} in {a.id}", gewijzigd)
    return {"status": "samengevoegd", "behoud": a.id, "weg": b.id, "zekerheid": a.zekerheid}


# ---------------------------------------------------------------- archiveren en gebruik


def _dag(waarde) -> date | None:
    return date.fromisoformat(waarde) if isinstance(waarde, str) and waarde else waarde


def archiveer(g: Geheugen) -> list[str]:
    """Archiveer wat vervaagd én lang ongebruikt is. Binnen het schrijfslot aanroepen."""
    gearchiveerd = []
    for rij in g.index.alle(status="actief"):
        if rij["type"] in ZONDER_ZEKERHEID or rij["zekerheid"] is None:
            continue
        laatst = _dag(rij["laatst_gebruikt"]) or _dag(rij["aangemaakt"]) or g.vandaag()
        if zekerheid.moet_naar_archief(g.effectief(rij), laatst, g.inst, g.vandaag()):
            n = Notitie.lees(Path(rij["pad"]))
            n.status = "gearchiveerd"
            g._opslaan(n)
            g.index.bij(n)
            logboek.schrijf(g.brain, "archiveer", id=n.id, zekerheid_na=g.effectief(n), door="slaapfase")
            gearchiveerd.append(n.id)
    return gearchiveerd


def gebruik_terugschrijven(g: Geheugen) -> int:
    """Zet `laatst_gebruikt` uit index/logboek in de frontmatter (één keer per nacht, niet bij elke lees)."""
    aantal = 0
    for rij in g.index.alle():
        if not rij["laatst_gebruikt"]:
            continue
        n = Notitie.lees(Path(rij["pad"]))
        nieuw = _dag(rij["laatst_gebruikt"])
        if n.laatst_gebruikt is None or nieuw > n.laatst_gebruikt:
            n.laatst_gebruikt = nieuw
            g._opslaan(n)
            g.index.bij(n)
            aantal += 1
    return aantal


# ---------------------------------------------------------------- slaapfase


def status_pad(g: Geheugen) -> Path:
    return g.brain / ".vor" / "slaapfase.json"


def slaapfase(g: Geheugen) -> dict:
    """Het deterministische deel van de nacht. Geeft een werklijst voor de archivaris terug."""
    begin = datetime.now().astimezone()
    with g._schrijven():
        g.index.herbouw()
        bijgewerkt = gebruik_terugschrijven(g)
        gearchiveerd = archiveer(g)
        from .index_md import schrijf_index_md

        schrijf_index_md(g)
        g.index.bij_handtekening()
        logboek.schrijf(g.brain, "slaapfase", gearchiveerd=len(gearchiveerd), gebruik=bijgewerkt, door="slaapfase")
        if g.commit_aan:
            git_brain.commit(g.brain, f"vor: slaapfase {g.vandaag().isoformat()}")
    werk = {
        "inbox": inbox_lijst(g),
        "dubbelen": dubbelen(g),
        "conflicten": g.conflicten()["conflicten"],
    }
    rapport = {
        "datum": g.vandaag().isoformat(),
        "begin": begin.isoformat(timespec="seconds"),
        "eind": datetime.now().astimezone().isoformat(timespec="seconds"),
        "gearchiveerd": gearchiveerd,
        "gebruik_bijgewerkt": bijgewerkt,
        "werk": {k: len(v) for k, v in werk.items()},
        "problemen": g.index.problemen,
    }
    status_pad(g).write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**rapport, "werklijst": werk}


def laatste_slaapfase(brain: Path) -> dict | None:
    pad = brain / ".vor" / "slaapfase.json"
    if not pad.exists():
        return None
    try:
        return json.loads(pad.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
