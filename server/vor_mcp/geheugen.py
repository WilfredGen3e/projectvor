"""De geheugenkern: alle lees- en schrijfacties op vor-brain.

Code rekent, Claude oordeelt (spec §1). `onthoud` vindt zelf kandidaten die op nieuwe kennis lijken en vraagt
Claude dan om een oordeel (nieuw, zelfde, aanvulling of tegenspraak); zekerheid, ID's, datums en status
berekent alleen deze module.

Elke schrijfactie: schrijfslot → notities bijwerken → logboek → index → INDEX.md → git-commit.
"""

from __future__ import annotations

import re
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Callable, Iterable

from . import git_brain, logboek, zekerheid
from .config import Config, laad
from .ids import MAPPEN, VOORVOEGSELS, Teller, dagboek_id
from .index import Index
from .notitie import ZONDER_ZEKERHEID, Notitie
from .slot import SlotTimeout, schrijfslot

OORDELEN = ("nieuw", "zelfde", "aanvulling", "tegenspraak")
HERKOMSTEN = ("gebruiker_expliciet", "gebruiker_terloops", "extern", "afgeleid")
OMGEKEERD = {
    "hoort_bij": "bevat", "over": "genoemd_in", "ondersteunt": "ondersteund_door",
    "weerspreekt": "weersproken_door", "volgt_uit": "leidt_tot", "vult_aan": "aangevuld_door",
    "vervangt": "vervangen_door", "besloten_op_basis_van": "basis_voor", "bron": "bron_van",
}
_ID = re.compile(r"^(?:[KVIBLPJS]-\d{6}|D-\d{4}-\d{2}-\d{2})$")

# Nooit opslaan (PRD: wachtwoorden, tokens, sleutels). Liever een keer te streng dan een lek in git.
GEHEIM_PATRONEN = [
    re.compile(r"(?i)\b(password|passwd|wachtwoord|secret|api[_-]?key|client[_-]?secret|token)\b\s*[:=]\s*\S{6,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}"),  # Telegram-bottoken
]


class GeheugenFout(ValueError):
    """Een fout die Claude aan de gebruiker kan uitleggen of zelf kan herstellen."""


def lijkt_geheim(tekst: str) -> bool:
    return any(p.search(tekst) for p in GEHEIM_PATRONEN)


def _trigrammen(tekst: str) -> set[str]:
    platte = " ".join(re.findall(r"\w+", tekst.lower()))
    return {platte[i:i + 3] for i in range(max(0, len(platte) - 2))}


def gelijkenis(a: str, b: str) -> float:
    ta, tb = _trigrammen(a), _trigrammen(b)
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 3)


class Geheugen:
    def __init__(self, brain: str | Path | None = None, *, vandaag: Callable[[], date] = date.today,
                 commit: bool = True, kaders: Iterable[str] | None = None, profiel: str | None = None):
        self.cfg: Config = laad(brain)
        self.brain = self.cfg.brain
        if not (self.brain / ".vor").is_dir():
            raise GeheugenFout(f"{self.brain} is geen vor-brain; draai `vor setup`")
        self.inst = self.cfg.instellingen
        # Kaderfilter (ADR 0007): None = alles (de eigenaar); anders alleen deze kaders. Een notitie buiten het
        # filter is voor deze sessie onzichtbaar: dezelfde melding als "bestaat niet".
        self.kaders: frozenset[str] | None = None
        # Naam van het beperkte profiel (VOR_PROFIEL): bepaalt welk eigen dagboek en welke inbox-herkomst.
        self.profiel = profiel if profiel and re.fullmatch(r"[a-z0-9_]{1,40}", profiel) else None
        if kaders is not None:
            gekozen = frozenset(k.strip() for k in kaders if k and k.strip())
            onbekend = gekozen - set(self.inst["kaders"])
            if onbekend:
                raise GeheugenFout(f"onbekend kader in het filter: {', '.join(sorted(onbekend))}")
            self.kaders = gekozen
        self.vandaag = vandaag
        self.commit_aan = commit
        self.index = Index(self.brain)
        self.teller = Teller(self.brain / ".vor" / "teller.json")
        self.index.zorg_actueel()

    def sluit(self) -> None:
        self.index.sluit()

    # ------------------------------------------------------------ hulpfuncties

    @contextmanager
    def _schrijven(self):
        try:
            with schrijfslot(self.brain / ".vor"):
                self.index.zorg_actueel(onder_slot=True)
                yield
        except SlotTimeout:
            raise GeheugenFout("het geheugen is bezig met een andere schrijfactie; probeer het zo opnieuw") from None

    def _klaar(self, bericht: str, gewijzigd: list[Notitie]) -> None:
        for n in gewijzigd:
            self.index.bij(n)
        from .index_md import schrijf_index_md  # laat: voorkomt kringimport
        schrijf_index_md(self)
        self.index.bij_handtekening()
        if self.commit_aan:
            git_brain.commit(self.brain, bericht)

    def _haal(self, id_: str) -> Notitie:
        if not isinstance(id_, str) or not _ID.match(id_):
            raise GeheugenFout(f"'{id_}' is geen geldig ID (bijv. K-000123)")
        pad = self.index.pad(id_)
        if not pad or not pad.exists():
            self.index.herbouw()
            pad = self.index.pad(id_)
        if not pad or not pad.exists():
            raise GeheugenFout(f"{id_} bestaat niet")
        return Notitie.lees(pad)

    def _pad_voor(self, n: Notitie) -> Path:
        if n.status in ("gearchiveerd", "vervangen", "samengevoegd"):
            return self.brain / "archief" / n.bestandsnaam()
        return self.brain / MAPPEN[n.type] / n.bestandsnaam()

    def _opslaan(self, n: Notitie) -> None:
        """Schrijf de notitie naar de juiste map; verplaats hem als zijn status dat vraagt."""
        doel = self._pad_voor(n)
        oud = n.pad
        n.schrijf(doel)
        if oud and oud.exists() and oud.resolve() != doel.resolve():
            oud.unlink()

    def effectief(self, n: Notitie | dict) -> float | None:
        z = n.zekerheid if isinstance(n, Notitie) else n["zekerheid"]
        if z is None:
            return None
        typ = n.type if isinstance(n, Notitie) else n["type"]
        lb = n.laatst_bevestigd if isinstance(n, Notitie) else n["laatst_bevestigd"]
        if isinstance(lb, str):
            lb = date.fromisoformat(lb)
        if lb is None:
            return z
        return zekerheid.effectief(z, lb, typ, self.inst, self.vandaag())

    def _kader_lijst(self) -> list[str]:
        """De kaders die deze sessie mag noemen (voor foutmeldingen); de rest blijft onzichtbaar."""
        return [k for k in self.inst["kaders"] if self.kaders is None or k in self.kaders]

    def zichtbaar(self, kader: str | None, type_: str) -> bool:
        if self.kaders is None:
            return True
        if type_ in ("dagboek", "bron") or kader is None:
            return False  # dagboek en bronnen kennen geen kader; ze zijn voor de eigenaar
        return kader in self.kaders

    def _haal_zichtbaar(self, id_: str) -> Notitie:
        """Zoals _haal, maar voor wat een sessie zelf opvraagt: buiten het filter bestaat niet."""
        n = self._haal(id_)
        if not self.zichtbaar(n.kader, n.type):
            raise GeheugenFout(f"{id_} bestaat niet")
        return n

    def _kort(self, n: Notitie) -> dict:
        uit = {"id": n.id, "type": n.type, "titel": n.titel, "status": n.status}
        if n.zekerheid is not None:
            uit["zekerheid"] = self.effectief(n)
        return uit

    def _bron_id(self, bron: str) -> str:
        """Een bron mag een S-ID zijn of een korte omschrijving; die wordt dan een bronnotitie."""
        bron = bron.strip()
        if re.match(r"^(gesprek|afgeleid):\d{4}-\d{2}-\d{2}$", bron):
            return bron  # wat de gebruiker zelf zegt: geen aparte bronnotitie, wel per dag geteld
        if re.match(r"^S-\d{6}$", bron):
            self._haal(bron)
            return bron
        if lijkt_geheim(bron):
            raise GeheugenFout("de bron lijkt een geheim te bevatten; sla geen wachtwoorden of tokens op")
        bestaand = self.index.bron_met_titel(bron)
        if bestaand:
            return bestaand
        n = Notitie(id=self.teller.nieuw("bron"), type="bron", titel=bron[:120], tekst=bron,
                    aangemaakt=self.vandaag())
        self._opslaan(n)
        self.index.bij(n)
        logboek.schrijf(self.brain, "aanmaak", id=n.id, door="vor-mcp")
        return n.id

    def _plafond(self, ids: list[str]) -> float:
        waarden = [self.effectief(self._haal(i)) for i in ids]
        waarden = [w for w in waarden if w is not None]
        return min(waarden) if waarden else 1.0

    def _standaardbron(self, herkomst: str) -> str:
        # Herhaling door de gebruiker op een andere dag telt als bevestiging; op dezelfde dag niet.
        if herkomst.startswith("gebruiker"):
            return f"gesprek:{self.vandaag().isoformat()}"
        if herkomst == "afgeleid":
            return f"afgeleid:{self.vandaag().isoformat()}"
        raise GeheugenFout("geef een bron op (URL, document of S-ID) bij herkomst extern")

    def _controleer_invoer(self, *, type_: str, herkomst: str, kader: str | None,
                           onderwerpen: list[str], tekst: str, titel: str) -> None:
        if type_ not in VOORVOEGSELS or type_ == "bron":
            toegestaan = ", ".join(t for t in VOORVOEGSELS if t != "bron")
            raise GeheugenFout(f"onbekend type '{type_}'; kies uit {toegestaan} (dagboek via de tool dagboek)")
        if type_ not in ZONDER_ZEKERHEID and herkomst not in HERKOMSTEN:
            raise GeheugenFout(f"onbekende herkomst '{herkomst}'; kies uit {', '.join(HERKOMSTEN)}")
        kaders = self._kader_lijst()
        if kader not in kaders:
            raise GeheugenFout(f"kader '{kader}' bestaat niet; kies uit {', '.join(kaders)}")
        vast = self.inst.get("onderwerpen") or []
        onbekend = [o for o in onderwerpen if vast and o not in vast]
        if onbekend:
            raise GeheugenFout(
                f"onderwerp(en) {', '.join(onbekend)} staan niet in de vaste lijst ({', '.join(vast)}); "
                "laat ze weg of stel de gebruiker voor ze toe te voegen"
            )
        if not tekst.strip():
            raise GeheugenFout("tekst is leeg")
        if lijkt_geheim(tekst) or lijkt_geheim(titel):
            raise GeheugenFout("dit lijkt een wachtwoord, token of sleutel te bevatten; dat slaat Vör nooit op")

    # ------------------------------------------------------------ onthoud

    def kandidaten(self, tekst: str, type_: str, *, max_: int = 3) -> list[dict]:
        drempel = float(self.inst["gelijkenis_drempel"])
        uit = []
        for id_, _ in self.index.zoek(tekst, limiet=20 if self.kaders is None else 200):
            rij = self.index.rij(id_)
            if not rij or rij["type"] != type_ or rij["status"] in ("vervangen", "samengevoegd"):
                continue
            if not self.zichtbaar(rij["kader"], rij["type"]):
                continue
            n = Notitie.lees(Path(rij["pad"]))
            score = gelijkenis(tekst, f"{n.titel} {n.tekst}")
            if score >= drempel:
                uit.append({**self._kort(n), "eerste_zin": n.eerste_zin, "gelijkenis": score})
        uit.sort(key=lambda k: k["gelijkenis"], reverse=True)
        return uit[:max_]

    def onthoud(self, tekst: str, *, titel: str | None = None, type_: str = "kennis",
                herkomst: str = "gebruiker_terloops", kader: str | None = None,
                onderwerpen: list[str] | None = None, synoniemen: list[str] | None = None,
                bron: str | None = None, oordeel: str | None = None, doel: str | None = None,
                volgt_uit: list[str] | None = None) -> dict:
        tekst = tekst.strip()
        volgt_uit = list(dict.fromkeys(volgt_uit or []))
        if type_ == "inzicht" and not volgt_uit:
            raise GeheugenFout("een inzicht volgt altijd uit andere notities; geef volgt_uit=[ID's] mee")
        titel = (titel or Notitie(id="", type=type_, titel="", tekst=tekst).eerste_zin or tekst)[:120].strip()
        onderwerpen = list(onderwerpen or [])
        self._controleer_invoer(type_=type_, herkomst=herkomst, kader=kader, onderwerpen=onderwerpen,
                                tekst=tekst, titel=titel)
        if oordeel is not None and oordeel not in OORDELEN:
            raise GeheugenFout(f"oordeel moet een van {', '.join(OORDELEN)} zijn")
        if oordeel in ("zelfde", "aanvulling", "tegenspraak") and not doel:
            raise GeheugenFout(f"bij oordeel '{oordeel}' hoort een doel (het ID van de bestaande notitie)")

        with self._schrijven():
            if oordeel is None:
                kandidaten = self.kandidaten(f"{titel} {tekst}", type_)
                if kandidaten:
                    return {
                        "status": "controleer",
                        "kandidaten": kandidaten,
                        "uitleg": "Er bestaat al iets dat erop lijkt. Vergelijk en roep onthoud opnieuw aan met "
                                  "oordeel=nieuw, zelfde, aanvulling of tegenspraak (en doel=<ID> behalve bij nieuw). "
                                  "Twijfel tussen zelfde en aanvulling: kies aanvulling.",
                    }
                oordeel = "nieuw"

            if oordeel == "zelfde" and type_ in ZONDER_ZEKERHEID:
                bestaand = self._haal_zichtbaar(doel)
                return {"status": "bestaat_al", "id": bestaand.id,
                        "uitleg": f"{bestaand.id} bestaat al; gebruik relateer om er iets aan te koppelen"}
            if oordeel == "zelfde":
                return self._bevestig_binnen_slot(doel, bron or self._standaardbron(herkomst),
                                                  expliciet=herkomst == "gebruiker_expliciet", door_onthoud=True)

            oud = self._haal_zichtbaar(doel) if doel else None
            if oud and oud.type != type_:
                raise GeheugenFout(f"{doel} is van type {oud.type}, niet {type_}")

            vandaag = self.vandaag()
            n = Notitie(
                id=self.teller.nieuw(type_), type=type_, titel=titel, tekst=tekst, kader=kader,
                onderwerpen=onderwerpen, synoniemen=list(synoniemen or []), aangemaakt=vandaag,
            )
            if type_ not in ZONDER_ZEKERHEID:
                n.herkomst = herkomst
                n.zekerheid = zekerheid.startwaarde(herkomst, self.inst)
                n.laatst_bevestigd = vandaag
                n.bronnen = [self._bron_id(bron or self._standaardbron(herkomst))]
            for bron_id in volgt_uit:
                self._haal_zichtbaar(bron_id)  # moet bestaan
                n.relaties.append({"soort": "volgt_uit", "doel": bron_id})
            if type_ == "inzicht":
                n.zekerheid = min(n.zekerheid, self._plafond(volgt_uit))
            gewijzigd = [n]
            antwoord: dict = {"status": "nieuw", "id": n.id, "zekerheid": n.zekerheid}

            if oordeel == "aanvulling":
                n.relaties.append({"soort": "vult_aan", "doel": oud.id})
                antwoord = {"status": "aanvulling", "id": n.id, "vult_aan": oud.id, "zekerheid": n.zekerheid}

            elif oordeel == "tegenspraak":
                n.relaties.append({"soort": "weerspreekt", "doel": oud.id})
                oud.tegenbewijs += 1
                sterk = (self.effectief(oud) or 0) > float(self.inst["sterk_drempel"])
                genoeg = oud.tegenbewijs >= int(self.inst["tegenbewijs_drempel"])
                if sterk and not genoeg and herkomst != "gebruiker_expliciet":
                    n.status = "tegenbewijs"
                    antwoord = {
                        "status": "tegenbewijs", "id": n.id, "weerspreekt": oud.id, "tegenbewijs": oud.tegenbewijs,
                        "uitleg": f"{oud.id} is sterke kennis; dit telt eerst als tegenbewijs "
                                  f"({oud.tegenbewijs} van {self.inst['tegenbewijs_drempel']}). Nog niet voorleggen.",
                    }
                else:
                    n.status = "conflict"
                    oud.status = "conflict"
                    antwoord = {
                        "status": "conflict", "id": n.id, "weerspreekt": oud.id,
                        "oud": {**self._kort(oud), "tekst": oud.tekst}, "nieuw": {**self._kort(n), "tekst": n.tekst},
                        "uitleg": "Leg beide versies in gewone woorden aan de gebruiker voor en vraag welke klopt; "
                                  "daarna los_conflict(winnaar, verliezer).",
                    }
                self._opslaan(oud)
                gewijzigd.append(oud)

            self._opslaan(n)
            logboek.schrijf(self.brain, "aanmaak" if oordeel == "nieuw" else oordeel, id=n.id, doel=doel,
                            herkomst=n.herkomst, zekerheid_na=n.zekerheid, door="claude")
            self._klaar(f"vor: {oordeel} {n.id}", gewijzigd)
            return antwoord

    # ------------------------------------------------------------ bevestig

    def bevestig(self, id_: str, bron: str | None = None, *, expliciet: bool = False) -> dict:
        with self._schrijven():
            return self._bevestig_binnen_slot(id_, bron, expliciet=expliciet)

    def _bevestig_binnen_slot(self, id_: str, bron: str | None, *, expliciet: bool,
                              door_onthoud: bool = False) -> dict:
        n = self._haal_zichtbaar(id_)
        if n.type in ZONDER_ZEKERHEID:
            raise GeheugenFout(f"{n.id} is een {n.type}; die heeft geen zekerheid")
        if n.status in ("vervangen", "samengevoegd"):
            raise GeheugenFout(f"{n.id} is {n.status} door {n.vervangen_door}; bevestig die notitie")
        if not expliciet and not bron:
            raise GeheugenFout("geef een bron op (onafhankelijke bevestiging), of expliciet=true als de gebruiker het zelf bevestigt")
        voor = n.zekerheid
        bron_id = self._bron_id(bron) if bron else None
        nieuwe_bron = bron_id is not None and bron_id not in n.bronnen
        if not expliciet and not nieuwe_bron:
            return {"status": "al_geteld", "id": n.id, "zekerheid": self.effectief(n),
                    "uitleg": "deze bron is al meegeteld; dezelfde bron telt één keer"}
        if nieuwe_bron:
            n.zekerheid = zekerheid.bevestig(n.zekerheid, self.inst)
            n.bronnen.append(bron_id)
            n.bevestigingen += 1
        if expliciet:
            n.zekerheid = zekerheid.bevestig_expliciet(n.zekerheid, self.inst)
        if n.type == "inzicht" and not expliciet:
            # Een inzicht is nooit zekerder dan de zwakste notitie waaruit het volgt (spec §7).
            n.zekerheid = min(n.zekerheid, self._plafond([r["doel"] for r in n.relaties if r.get("soort") == "volgt_uit"]))
        n.laatst_bevestigd = self.vandaag()
        hersteld = n.status == "gearchiveerd"
        if hersteld:
            n.status = "actief"
        self._opslaan(n)
        logboek.schrijf(self.brain, "herstel" if hersteld else "bevestig", id=n.id, bron=bron_id,
                        zekerheid_voor=voor, zekerheid_na=n.zekerheid, door="claude")
        self._klaar(f"vor: bevestig {n.id}", [n])
        uit = {"status": "bevestigd", "id": n.id, "zekerheid_voor": voor, "zekerheid_na": n.zekerheid}
        if door_onthoud:
            uit["uitleg"] = "zelfde feit: bestaande notitie bevestigd, geen nieuwe gemaakt"
        if hersteld:
            uit["hersteld_uit_archief"] = True
        return uit

    # ------------------------------------------------------------ lezen en zoeken

    def lees(self, id_: str) -> dict:
        self.index.zorg_actueel()
        n = self._haal_zichtbaar(id_)
        relaties = []
        for r in self.index.relaties_van(n.id):
            doel = self.index.rij(r["naar"])
            if doel and not self.zichtbaar(doel["kader"], doel["type"]):
                continue  # relaties naar onzichtbare notities bestaan voor deze sessie niet
            relaties.append({"soort": r["soort"], "id": r["naar"], "titel": doel["titel"] if doel else None})
        for r in self.index.relaties_naar(n.id):
            bron = self.index.rij(r["van"])
            if bron and not self.zichtbaar(bron["kader"], bron["type"]):
                continue
            relaties.append({"soort": OMGEKEERD.get(r["soort"], r["soort"]), "id": r["van"],
                             "titel": bron["titel"] if bron else None})
        logboek.schrijf(self.brain, "lees", id=n.id, door="claude")
        self.index.gebruikt([n.id], self.vandaag())
        uit = {**self._kort(n), "kader": n.kader, "onderwerpen": n.onderwerpen, "tekst": n.tekst,
               "relaties": relaties}
        if n.zekerheid is not None:
            uit.update(zekerheid_opgeslagen=n.zekerheid, herkomst=n.herkomst, bevestigingen=n.bevestigingen,
                       laatst_bevestigd=n.laatst_bevestigd.isoformat() if n.laatst_bevestigd else None)
        if n.vervangen_door:
            uit["vervangen_door"] = n.vervangen_door
        return uit

    def zoek(self, vraag: str, *, kader: str | None = None, min_zekerheid: float = 0.0, max_: int = 10,
             ook_archief: bool = False) -> dict:
        if kader is not None and kader not in self._kader_lijst():
            raise GeheugenFout(f"kader '{kader}' bestaat niet; kies uit {', '.join(self._kader_lijst())}")
        max_ = max(1, min(int(max_), 25))
        self.index.zorg_actueel()
        treffers = []
        for id_, _ in self.index.zoek(vraag, limiet=100 if self.kaders is None else 1000):
            rij = self.index.rij(id_)
            if not rij or rij["status"] in ("vervangen", "samengevoegd") or rij["type"] == "bron":
                continue  # bronnen zijn herkomst, geen kennis; je ziet ze via lees
            if not self.zichtbaar(rij["kader"], rij["type"]):
                continue
            if rij["status"] == "gearchiveerd" and not ook_archief:
                continue
            if kader and rij["kader"] != kader:
                continue
            eff = self.effectief(rij)
            if eff is not None and eff < min_zekerheid:
                continue
            treffer = {"id": id_, "titel": rij["titel"], "type": rij["type"], "eerste_zin": rij["eerste_zin"]}
            if eff is not None:
                treffer["zekerheid"] = eff
            if rij["status"] != "actief":
                treffer["status"] = rij["status"]
            treffers.append(treffer)
            if len(treffers) >= max_:
                break
        ids = [t["id"] for t in treffers]
        logboek.schrijf(self.brain, "zoek", vraag=vraag[:200], ids=ids, door="claude")
        self.index.gebruikt(ids, self.vandaag())
        return {"status": "ok", "aantal": len(treffers), "treffers": treffers}

    # ------------------------------------------------------------ relaties en conflicten

    def relateer(self, van: str, soort: str, naar: str) -> dict:
        soorten = self.inst["relatiesoorten"]
        if soort not in soorten:
            raise GeheugenFout(f"onbekende relatie '{soort}'; kies uit {', '.join(soorten)}")
        if van == naar:
            raise GeheugenFout("een notitie kan geen relatie met zichzelf hebben")
        with self._schrijven():
            a, b = self._haal_zichtbaar(van), self._haal_zichtbaar(naar)
            if any(r.get("soort") == soort and r.get("doel") == b.id for r in a.relaties):
                return {"status": "bestond_al", "van": a.id, "soort": soort, "naar": b.id}
            a.relaties.append({"soort": soort, "doel": b.id})
            gewijzigd = [a]
            if soort == "weerspreekt":
                a.status = b.status = "conflict"
                self._opslaan(b)
                gewijzigd.append(b)
            self._opslaan(a)
            logboek.schrijf(self.brain, "relateer", id=a.id, soort=soort, doel=b.id, door="claude")
            self._klaar(f"vor: relateer {a.id} {soort} {b.id}", gewijzigd)
            return {"status": "gerelateerd", "van": a.id, "soort": soort, "naar": b.id}

    def conflicten(self, *, alle: bool = False) -> dict:
        """Open tegenspraak. `alle=True` negeert het kaderfilter (alleen voor de index van de eigenaar)."""
        self.index.zorg_actueel()
        paren, gezien = [], set()
        for rij in self.index.alle(status="conflict"):
            for r in self.index.relaties_van(rij["id"]):
                if r["soort"] != "weerspreekt":
                    continue
                sleutel = tuple(sorted((r["van"], r["naar"])))
                ander = self.index.rij(r["naar"])
                if sleutel in gezien or not ander or ander["status"] != "conflict":
                    continue
                if not alle and not (self.zichtbaar(rij["kader"], rij["type"])
                                     and self.zichtbaar(ander["kader"], ander["type"])):
                    continue
                gezien.add(sleutel)
                paren.append({
                    "nieuw": {"id": rij["id"], "titel": rij["titel"], "eerste_zin": rij["eerste_zin"]},
                    "oud": {"id": ander["id"], "titel": ander["titel"], "eerste_zin": ander["eerste_zin"]},
                })
        return {"status": "ok", "aantal": len(paren), "conflicten": paren}

    def los_conflict(self, winnaar: str, verliezer: str, tekst: str | None = None) -> dict:
        """Voer de keuze van de gebruiker uit. Claude beslist dit nooit zelf.

        Bevestigen telt voor alles wat in de winnende notitie staat. Zegt de gebruiker minder (of iets anders)
        dan de notitie, geef dan `tekst` mee: alleen wat hij zei. De oude tekst blijft terug te vinden in git.
        """
        if tekst is not None and (not tekst.strip() or lijkt_geheim(tekst)):
            raise GeheugenFout("tekst is leeg of lijkt een geheim te bevatten")
        with self._schrijven():
            w, v = self._haal_zichtbaar(winnaar), self._haal_zichtbaar(verliezer)
            gekoppeld = any(r.get("soort") == "weerspreekt" and r.get("doel") == v.id for r in w.relaties) or any(
                r.get("soort") == "weerspreekt" and r.get("doel") == w.id for r in v.relaties
            )
            if not gekoppeld:
                raise GeheugenFout(f"{w.id} en {v.id} weerspreken elkaar niet volgens het geheugen")
            w.status = "actief"
            if tekst is not None and tekst.strip() != w.tekst.strip():
                w.tekst = tekst.strip()
                w.titel = (Notitie(id="", type=w.type, titel="", tekst=w.tekst).eerste_zin or w.tekst)[:120].strip()
            if w.zekerheid is not None:
                w.zekerheid = zekerheid.bevestig_expliciet(w.zekerheid, self.inst)
                w.laatst_bevestigd = self.vandaag()
            w.relaties = [r for r in w.relaties if not (r.get("soort") == "weerspreekt" and r.get("doel") == v.id)]
            w.relaties.append({"soort": "vervangt", "doel": v.id})
            v.status = "vervangen"
            v.vervangen_door = w.id
            self._opslaan(w)
            self._opslaan(v)
            logboek.schrijf(self.brain, "besluit_conflict", id=w.id, doel=v.id, zekerheid_na=w.zekerheid,
                            tekst_aangepast=True if tekst is not None and tekst.strip() else None,
                            door="gebruiker")
            self._klaar(f"vor: besluit_conflict {w.id} boven {v.id}", [w, v])
            return {"status": "opgelost", "winnaar": w.id, "zekerheid": w.zekerheid, "vervangen": v.id}

    def vergeet(self, ids: list[str], reden: str) -> dict:
        """Zet notities in het archief omdat de gebruiker dat zegt (bijvoorbeeld testinhoud). Nooit op eigen gezag.

        Niets wordt gewist: de notities staan in `archief/` en in git, en komen terug bij een nieuwe bevestiging.
        Het dagboek en bronnen blijven staan. Een open conflict met een vergeten notitie wordt opgeheven.
        Notities die nog naar een vergeten notitie verwijzen, komen terug als `verwijzen_nog_naar`: de gebruiker
        beslist of die ook weg mogen.
        """
        if not reden or not reden.strip():
            raise GeheugenFout("reden ontbreekt: noteer wat de gebruiker zei")
        if lijkt_geheim(reden):
            raise GeheugenFout("reden lijkt een geheim te bevatten")
        ids = list(dict.fromkeys(ids))
        if not ids:
            raise GeheugenFout("geen ID's opgegeven")
        with self._schrijven():
            notities = [self._haal_zichtbaar(i) for i in ids]
            for n in notities:
                if n.type in ("dagboek", "bron"):
                    raise GeheugenFout(f"{n.id} is een {n.type}; dat blijft staan")
            weg = {n.id for n in notities}
            gewijzigd, al_weg = [], []
            for n in notities:
                if n.status == "gearchiveerd":
                    al_weg.append(n.id)
                    continue
                n.status = "gearchiveerd"
                self._opslaan(n)
                gewijzigd.append(n)
                logboek.schrijf(self.brain, "vergeet", id=n.id, reden=reden.strip()[:200], door="gebruiker")
            # Alle levende notities (niet vergeten): weerspreekt staat maar aan één kant, dus kijk naar beide.
            levend = {}
            for rij in self.index.alle():
                if rij["status"] in ("actief", "conflict") and rij["id"] not in weg:
                    levend[rij["id"]] = Notitie.lees(Path(rij["pad"]))
            veranderd, verwijzers = set(), []
            for n in levend.values():
                naar_weg = [r for r in n.relaties if r.get("doel") in weg]
                if any(r.get("soort") == "weerspreekt" for r in naar_weg):
                    n.relaties = [r for r in n.relaties if not (r.get("soort") == "weerspreekt" and r.get("doel") in weg)]
                    veranderd.add(n.id)
                if n.type != "dagboek" and any(r.get("soort") not in ("weerspreekt", "genoemd_in") for r in naar_weg):
                    verwijzers.append({"id": n.id, "titel": n.titel})
            nog_in_conflict = set()
            for n in levend.values():
                for r in n.relaties:
                    if r.get("soort") == "weerspreekt" and r.get("doel") in levend:
                        nog_in_conflict.update({n.id, r["doel"]})
            for n in levend.values():
                if n.status == "conflict" and n.id not in nog_in_conflict:
                    n.status = "actief"
                    veranderd.add(n.id)
            for i in sorted(veranderd):
                self._opslaan(levend[i])
                gewijzigd.append(levend[i])
            if gewijzigd:
                self._klaar(f"vor: vergeet {', '.join(sorted(weg))}", gewijzigd)
        uit = {"status": "vergeten", "vergeten": sorted(weg - set(al_weg)), "al_gearchiveerd": al_weg}
        if verwijzers:
            uit["verwijzen_nog_naar"] = verwijzers
        return uit

    # ------------------------------------------------------------ dagboek

    def dagboek(self, actie: str = "lees", tekst: str | None = None, datum: str | None = None) -> dict:
        if self.kaders is not None and self.profiel is None:
            raise GeheugenFout("het dagboek is niet beschikbaar in deze sessie")
        try:
            dag = date.fromisoformat(datum) if datum else self.vandaag()
        except ValueError as e:
            raise GeheugenFout("datum moet JJJJ-MM-DD zijn") from e
        id_ = dagboek_id(dag)
        # Een beperkt profiel heeft een eigen dagboek buiten de notitiemappen: niet in de index, dus nooit een
        # treffer bij een ander, en het dagboek van de eigenaar blijft onzichtbaar.
        eigen = self.kaders is not None
        map_ = self.brain / "profielen" / self.profiel / "dagboek" if eigen else self.brain / "dagboek"
        pad = map_ / f"{id_}.md"
        if actie == "lees":
            if not pad.exists():
                return {"status": "leeg", "id": id_, "tekst": ""}
            if eigen:
                return {"status": "ok", "id": id_, "tekst": pad.read_text(encoding="utf-8").strip(), "relaties": []}
            n = Notitie.lees(pad)
            logboek.schrijf(self.brain, "lees", id=id_, door="claude")
            return {"status": "ok", "id": id_, "tekst": n.tekst,
                    "relaties": [{"soort": r["soort"], "id": r["doel"]} for r in n.relaties]}
        if actie != "schrijf":
            raise GeheugenFout("actie moet 'lees' of 'schrijf' zijn")
        if not tekst or not tekst.strip():
            raise GeheugenFout("tekst is leeg")
        if lijkt_geheim(tekst):
            raise GeheugenFout("dit lijkt een wachtwoord, token of sleutel te bevatten; dat slaat Vör nooit op")
        if dag > self.vandaag():
            raise GeheugenFout("het dagboek gaat niet over de toekomst")
        if eigen:
            with self._schrijven():
                map_.mkdir(parents=True, exist_ok=True)
                oud = pad.read_text(encoding="utf-8") if pad.exists() else f"# Dagboek {dag.isoformat()}\n"
                tijd = f"{logboek.nu():%H:%M} " if dag == self.vandaag() else ""
                pad.write_text(f"{oud.rstrip()}\n- {tijd}{tekst.strip()}\n", encoding="utf-8")
                logboek.schrijf(self.brain, "dagboek", id=id_, profiel=self.profiel, door="claude")
                if self.commit_aan:
                    git_brain.commit(self.brain, f"vor: dagboek {self.profiel} {id_}")
            return {"status": "bijgewerkt", "id": id_}
        with self._schrijven():
            if pad.exists():
                n = Notitie.lees(pad)
            else:
                n = Notitie(id=id_, type="dagboek", titel=f"Dagboek {dag.isoformat()}", aangemaakt=dag)
            tijd = logboek.nu().strftime("%H:%M") if dag == self.vandaag() else None
            regel = f"- {tijd} {tekst.strip()}" if tijd else f"- {tekst.strip()}"
            n.tekst = (n.tekst.rstrip() + "\n" + regel).strip()
            for gevonden in dict.fromkeys(re.findall(r"\[\[([A-Z]-[\d-]+)\]\]", tekst)):
                if _ID.match(gevonden) and not any(r.get("doel") == gevonden for r in n.relaties):
                    n.relaties.append({"soort": "over", "doel": gevonden})
            self._opslaan(n)
            logboek.schrijf(self.brain, "dagboek", id=id_, door="claude")
            self._klaar(f"vor: dagboek {id_}", [n])
            return {"status": "bijgewerkt", "id": id_}

    # ------------------------------------------------------------ onderhoud

    def revert(self, commit: str, *, droog: bool = False) -> dict:
        """Draai één commit in de brain terug (nieuwe commit, historie blijft). Logboek en teller blijven staan."""
        from .index_md import schrijf_index_md

        with self._schrijven():
            try:
                onderwerp = git_brain.revert_begin(self.brain, commit)
            except git_brain.GitFout as e:
                raise GeheugenFout(str(e)) from None
            if droog:
                git_brain.revert_afbreken(self.brain)
                return {"status": "droog", "commit": commit, "onderwerp": onderwerp}
            self.index.herbouw()
            logboek.schrijf(self.brain, "revert", commit=commit, onderwerp=onderwerp, door="gebruiker")
            schrijf_index_md(self)
            self.index.bij_handtekening()
            if not git_brain.commit(self.brain, f"vor: revert {commit} ({onderwerp})"):
                git_brain.revert_afbreken(self.brain)
                self.index.herbouw()
                raise GeheugenFout(f"commit {commit} draaide niets terug")
        return {"status": "teruggedraaid", "commit": commit, "onderwerp": onderwerp,
                "problemen": self.index.problemen}

    def herbouw(self) -> dict:
        with schrijfslot(self.brain / ".vor"):
            aantal = self.index.herbouw()
            from .index_md import schrijf_index_md
            schrijf_index_md(self)
            self.index.bij_handtekening()
        return {"status": "ok", "notities": aantal, "problemen": self.index.problemen}


def nieuwe_brain_voor_test(doel: Path, repo: Path) -> Path:
    """Maak een lege brain uit brain-template (voor tests en proefdraaien)."""
    shutil.copytree(repo / "brain-template", doel, dirs_exist_ok=True)
    return doel
