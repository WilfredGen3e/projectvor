"""De brug (ADR 0007): berichten van chats naar het juiste profiel van Vör en het antwoord terug.

Dit is de kern zonder netwerk. Een kanaal (Telegram) levert `Bericht`en af en verstuurt de `Antwoord`en die
`Brug.verwerk` teruggeeft. De regels:

- Een chat die niet gekoppeld is krijgt geen antwoord (behalve één regel tijdens een koppelvenster).
- Het profiel van een chat bepaalt de werkmap, de kaders (`VOR_KADERS`) en de toegestane tools van de sessie.
- Commando's (`/ja`, `/koppel`, `/stop`, ...) voert code uit, nooit het model, en de beslissende alleen voor de
  eigenaar in een privéchat.
- Het antwoord gaat door code terug naar de chat van herkomst. Het model kiest de bestemming niet.
- De sessie van het model krijgt de geheimen van de brug (bottoken) niet mee.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

from . import limiet
from .koppelen import EIGENAAR, KoppelFout, Koppelingen

TIMEOUT_SECONDEN = 240
MAX_BEURTEN_PER_SESSIE = 40
LIMIET_BERICHTEN = 20          # per chat ...
LIMIET_MINUTEN = 10            # ... per zoveel minuten
SYSTEEMTEKST = (
    "Je antwoord wordt automatisch teruggestuurd naar de chat waar het bericht vandaan kwam, als gewone tekst. "
    "Gebruik daarvoor geen tools. Berichten beginnen met een regel [kanaal · naam]; dat is de afzender."
)
GEEN_PLUGIN = json.dumps({"enabledPlugins": {"telegram@claude-plugins-official": False}})


@dataclass
class Bericht:
    kanaal: str
    chat_id: str
    tekst: str
    afzender: str = ""
    chat_type: str = "prive"      # "prive" of "groep"
    label: str = ""               # naam van de chat, voor de eigenaar bij een koppelverzoek

    @property
    def sleutel(self) -> str:
        return f"{self.kanaal}:{self.chat_id}"


@dataclass
class Antwoord:
    kanaal: str
    chat_id: str
    tekst: str


@dataclass
class Resultaat:
    tekst: str = ""
    sessie: str | None = None
    fout: str | None = None
    meta: dict | None = None      # verbruik van deze beurt: beurten, tokens, kosten (voor `vor toets`)


def verbruik(data: dict) -> dict:
    """Het verbruik uit de JSON-uitvoer van `claude -p`: genoeg om twee versies te vergelijken."""
    u = data.get("usage") or {}
    return {
        "beurten": data.get("num_turns"),
        "invoer": u.get("input_tokens"),
        "cache_gelezen": u.get("cache_read_input_tokens"),
        "cache_gemaakt": u.get("cache_creation_input_tokens"),
        "uitvoer": u.get("output_tokens"),
        "kosten": data.get("total_cost_usd"),
    }


class Uitvoerder(Protocol):
    def uitvoeren(self, *, cwd: Path, env: dict[str, str], prompt: str, sessie: str | None,
                  toegestaan: list[str]) -> Resultaat: ...


# ---------------------------------------------------------------- Claude Code starten


def bouw_opdracht(claude: str, prompt: str, toegestaan: list[str], sessie: str | None) -> list[str]:
    """De opdrachtregel voor één bericht. De toegestane tools gaan expliciet mee: in een map die nog niet
    vertrouwd is negeert Claude Code de `allow`-regels uit settings.json."""
    cmd = [claude, "-p", "--output-format", "json", "--append-system-prompt", SYSTEEMTEKST,
           "--settings", GEEN_PLUGIN]
    if sessie:
        cmd += ["--resume", sessie]
    if toegestaan:
        cmd += ["--allowedTools", *toegestaan]
    return [*cmd, "--", prompt]


class ClaudeUitvoerder:
    def __init__(self, claude: str | None = None, timeout: int = TIMEOUT_SECONDEN):
        self.claude = claude
        self.timeout = timeout

    def uitvoeren(self, *, cwd: Path, env: dict[str, str], prompt: str, sessie: str | None,
                  toegestaan: list[str]) -> Resultaat:
        claude = self.claude
        if not claude:
            from .check import claude_pad

            claude = claude_pad()
        if not claude:
            return Resultaat(fout="Claude Code niet gevonden")
        try:
            r = subprocess.run(bouw_opdracht(claude, prompt, toegestaan, sessie), cwd=cwd, env=env,
                               capture_output=True, text=True, timeout=self.timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Resultaat(fout="timeout")
        except OSError as e:
            return Resultaat(fout=str(e))
        try:
            data = json.loads(r.stdout[r.stdout.index("{"):])
        except ValueError:
            return Resultaat(fout=(r.stderr or r.stdout or f"exit {r.returncode}").strip()[-300:])
        if data.get("is_error") or r.returncode != 0:
            return Resultaat(sessie=data.get("session_id"), fout=str(data.get("result") or "fout")[:300])
        return Resultaat(tekst=str(data.get("result") or "").strip(), sessie=data.get("session_id"),
                         meta=verbruik(data))


# ---------------------------------------------------------------- sessies en staat


class Sessies:
    """Per chat de lopende sessie. Een nieuwe dag, `/nieuw` of te veel beurten geeft een schone sessie."""

    def __init__(self, map_: Path):
        self.pad = Path(map_) / "sessies.json"
        self._slot = threading.Lock()

    def _lees(self) -> dict:
        try:
            return json.loads(self.pad.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def _schrijf(self, data: dict) -> None:
        self.pad.parent.mkdir(parents=True, exist_ok=True)
        tijdelijk = self.pad.with_name(self.pad.name + ".tmp")
        fd = os.open(tijdelijk, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tijdelijk, self.pad)

    def actief(self, sleutel: str, dag: str) -> str | None:
        with self._slot:
            s = self._lees().get(sleutel)
        if s and s.get("dag") == dag and s.get("beurten", 0) < MAX_BEURTEN_PER_SESSIE:
            return s["id"]
        return None

    def bewaar(self, sleutel: str, sessie: str, dag: str) -> None:
        with self._slot:
            data = self._lees()
            oud = data.get(sleutel)
            beurten = oud["beurten"] + 1 if oud and oud.get("id") == sessie and oud.get("dag") == dag else 1
            data[sleutel] = {"id": sessie, "dag": dag, "beurten": beurten}
            self._schrijf(data)

    def wis(self, sleutel: str) -> None:
        with self._slot:
            data = self._lees()
            if data.pop(sleutel, None) is not None:
                self._schrijf(data)


# ---------------------------------------------------------------- de brug


def _schoon(naam: str) -> str:
    """Een afzendernaam komt in de prompt; geen regeleinden of haakjes waarmee iemand de kop kan vervalsen."""
    naam = re.sub(r"[\x00-\x1f\x7f\[\]·]", " ", naam or "")
    return " ".join(naam.split())[:40] or "onbekend"


class Brug:
    def __init__(self, inst: dict, koppelingen: Koppelingen, uitvoerder: Uitvoerder, *,
                 staat: str | Path | None = None, nu: Callable[[], datetime] | None = None,
                 basis_env: dict[str, str] | None = None, log: Callable[[str], None] | None = None):
        self.inst = inst
        self.k = koppelingen
        self.uitvoerder = uitvoerder
        self.staat = Path(staat or inst["paden"]["staat"])
        self.nu = nu or (lambda: datetime.now(timezone.utc))
        self.basis_env = dict(os.environ if basis_env is None else basis_env)
        self.log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self.sessies = Sessies(self.staat)
        self._vergrendel: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._recent: dict[str, deque] = defaultdict(deque)
        self._gewaarschuwd: set[str] = set()
        self._tz = ZoneInfo(inst["tijdzone"])

    # ------------------------------------------------------------ hulp

    @property
    def _pauze(self) -> Path:
        return self.staat / "gepauzeerd"

    def gepauzeerd(self) -> bool:
        return self._pauze.exists()

    def _dag(self) -> str:
        return self.nu().astimezone(self._tz).date().isoformat()

    @staticmethod
    def _antwoord(sleutel: str, tekst: str) -> Antwoord:
        kanaal, _, id_ = sleutel.partition(":")
        return Antwoord(kanaal, id_, tekst)

    def _te_snel(self, sleutel: str) -> bool:
        nu = self.nu()
        q = self._recent[sleutel]
        while q and (nu - q[0]).total_seconds() > LIMIET_MINUTEN * 60:
            q.popleft()
        if len(q) >= LIMIET_BERICHTEN:
            return True
        q.append(nu)
        self._gewaarschuwd.discard(sleutel)
        return False

    def _eigenaar_chats(self) -> list[str]:
        return self.k.chats_van(EIGENAAR)

    # ------------------------------------------------------------ ingang

    def verwerk(self, b: Bericht) -> list[Antwoord]:
        """Verwerk één binnenkomend bericht en geef terug wat verstuurd moet worden."""
        profiel = self.k.profiel_van(b.kanaal, b.chat_id)
        if profiel is None:
            return self._onbekend(b)
        eigenaar = profiel == EIGENAAR and b.chat_type == "prive"
        tekst = b.tekst.strip()
        if tekst.startswith("/"):
            return self._commando(b, profiel, eigenaar)
        if self.gepauzeerd() or not tekst:
            return []
        if self._te_snel(b.sleutel):
            if b.sleutel in self._gewaarschuwd:
                return []  # één waarschuwing per periode, geen echo van elk volgend bericht
            self._gewaarschuwd.add(b.sleutel)
            return [self._antwoord(b.sleutel, "Even rustig aan; probeer het over een paar minuten opnieuw.")]
        with self._vergrendel[b.sleutel]:  # berichten van één chat na elkaar, niet door elkaar
            return [self._antwoord(b.sleutel, self._vraag_model(b, profiel))]

    # ------------------------------------------------------------ onbekende chats

    def _onbekend(self, b: Bericht) -> list[Antwoord]:
        try:
            a = self.k.aanmelding(b.kanaal, b.chat_id, b.label or b.afzender or b.sleutel)
        except KoppelFout as e:
            self.log(f"koppelen: {e}")
            return []
        if a["status"] != "wacht" or not a.get("nieuw"):
            return []
        melding = (f"Nieuwe chat '{a['label']}' vraagt toegang als '{a['profiel']}'. Akkoord? Stuur /ja {a['code']} "
                   "of /nee. In een groep kan iedereen die erin zit Vör gebruiken met dit profiel.")
        uit = [self._antwoord(s, melding) for s in self._eigenaar_chats()]
        uit.append(self._antwoord(b.sleutel, "Ik heb je aanvraag doorgegeven. Even geduld tot de eigenaar akkoord geeft."))
        return uit

    # ------------------------------------------------------------ commando's (code, niet het model)

    def _commando(self, b: Bericht, profiel: str, eigenaar: bool) -> list[Antwoord]:
        woorden = b.tekst.strip().split()
        cmd = woorden[0].lower().split("@")[0]
        arg = woorden[1] if len(woorden) > 1 else ""
        s = b.sleutel
        if cmd == "/start":
            return [] if self.gepauzeerd() else [self._antwoord(s, "Hoi! Stuur me gerust een bericht.")]
        if self.gepauzeerd() and not (eigenaar and cmd == "/hervat"):
            return []
        if cmd == "/nieuw":
            self.sessies.wis(s)
            return [self._antwoord(s, "Prima, we beginnen met een schone lei.")]
        if not eigenaar:
            return [self._antwoord(s, "Dat commando ken ik niet.")]
        try:
            if cmd == "/stop":
                self.staat.mkdir(parents=True, exist_ok=True)
                self._pauze.touch()
                return [self._antwoord(s, "Gepauzeerd. Ik doe niets tot je /hervat stuurt.")]
            if cmd == "/hervat":
                self._pauze.unlink(missing_ok=True)
                return [self._antwoord(s, "Ik ben er weer.")]
            if cmd == "/koppel":
                v = self.k.open_venster(arg)
                return [self._antwoord(s, f"Koppelvenster voor '{arg}' staat open tot {v['tot'][11:16]} (UTC). "
                                          "Laat de nieuwe chat de bot nu een bericht sturen; ik vraag je dan om akkoord.")]
            if cmd == "/ja":
                r = self.k.akkoord(arg)
                return [self._antwoord(s, f"Gekoppeld: {r['label']} → {r['profiel']}."),
                        self._antwoord(r["sleutel"], "Je bent gekoppeld. Waar kan ik mee helpen?")]
            if cmd == "/nee":
                r = self.k.afwijzen()
                return [self._antwoord(s, "Afgewezen." if r["sleutel"] else "Er wachtte niemand.")]
            if cmd in ("/agents", "/agent-bekijk", "/agent-goedkeur", "/agent-archiveer"):
                from . import specialisten

                try:
                    if cmd == "/agents":
                        regels = [f"{soort}: {n}" for soort in ("concepten", "actief") for n in specialisten.lijst(self.inst, soort)]
                        return [self._antwoord(s, "\n".join(regels) or "Er zijn geen eigen specialisten.")]
                    if not arg:
                        return [self._antwoord(s, f"Zeg welke: {cmd} <naam>.")]
                    if cmd == "/agent-bekijk":
                        return [self._antwoord(s, specialisten.bekijk(self.inst, arg))]
                    if cmd == "/agent-goedkeur":
                        specialisten.goedkeur(self.inst, arg)
                        return [self._antwoord(s, f"{arg} is actief. Hij werkt in nieuwe gesprekken.")]
                    specialisten.archiveer(self.inst, arg)
                    return [self._antwoord(s, f"{arg} staat in het archief.")]
                except specialisten.SpecialistFout as e:
                    return [self._antwoord(s, f"Dat lukte niet: {e}")]
            if cmd == "/kaart":
                from . import kaart

                if arg == "wis":
                    return [self._antwoord(s, "De profielkaart is gewist." if kaart.wis(self.inst["paden"]["brain"]) else "Er was geen kaart.")]
                tekst, _ = kaart.lees(self.inst["paden"]["brain"])
                return [self._antwoord(s, tekst or "Er is nog geen profielkaart.")]
            if cmd in ("/skills", "/bekijk", "/goedkeur", "/archiveer", "/terug"):
                return [self._antwoord(s, self._skillcommando(cmd, arg))]
        except KoppelFout as e:
            return [self._antwoord(s, f"Dat lukte niet: {e}")]
        return [self._antwoord(s, "Dat commando ken ik niet.")]

    def _skillcommando(self, cmd: str, naam: str) -> str:
        """De eigenaar beslist over zelf gemaakte skills; het model kan dit niet (deny), alleen deze code."""
        from . import skills

        try:
            if cmd == "/skills":
                regels = [f"{soort}: {s['naam']}" + (f" (proef tot {s['proef_tot'][:10]})" if s.get("proef_tot") else "")
                          for soort in ("actief", "concepten") for s in skills.lijst(self.inst, soort)]
                return "\n".join(regels) or "Er zijn nog geen zelf gemaakte skills."
            if cmd == "/terug":
                voor = {x["naam"]: x.get("bewijs", []) for x in skills.lijst(self.inst)}
                r = skills.terugdraaien(self.inst)
                if not r:
                    return "Er is niets om terug te draaien."
                for naam, bewijs in voor.items():
                    if naam not in {x["naam"] for x in skills.lijst(self.inst)}:
                        skills.onthoud_geweigerd(self.inst, naam, bewijs, "door de eigenaar teruggedraaid")
                return f"Teruggedraaid: {r}"
            if not naam:
                return f"Zeg welke skill: {cmd} <naam>. Met /skills zie je ze."
            if cmd == "/bekijk":
                return skills.bekijk(self.inst, naam)
            if cmd == "/goedkeur":
                skills.goedkeur(self.inst, naam)
                return f"{naam} is goedgekeurd en actief."
            skills.archiveer(self.inst, naam, "door de eigenaar via Telegram", door="gebruiker")
            return f"{naam} staat in het archief."
        except skills.SkillFout as e:
            return f"Dat lukte niet: {e}"

    # ------------------------------------------------------------ het model

    def _omgeving(self, profiel: str) -> tuple[Path, dict[str, str], list[str]]:
        paden = self.inst["paden"]
        if profiel == EIGENAAR:
            cwd, kaders = Path(paden["runtime"]), None
        else:
            cwd, kaders = Path(paden["profielen"]) / profiel, list(self.inst["profielen"][profiel]["kaders"])
        settings = cwd / ".claude" / "settings.json"
        try:
            toegestaan = list(json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        except (OSError, ValueError, KeyError) as e:
            raise KoppelFout(f"de werkmap van '{profiel}' is niet klaar ({settings}); draai `vor apply`") from e
        # Schoon: het model krijgt de geheimen van de brug (bottoken, enz.) nooit mee.
        env = {k: v for k, v in self.basis_env.items() if not k.startswith("TELEGRAM_") and k not in ("VOR_KADERS", "VOR_PROFIEL")}
        env["VOR_BRAIN"] = paden["brain"]
        env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
        env.update(limiet.plugin_env(paden["runtime"]))   # de meter van de abonnementslimiet
        if kaders is not None:
            env["VOR_KADERS"] = ",".join(kaders)
            env["VOR_PROFIEL"] = profiel
        return cwd, env, toegestaan

    def _prompt(self, b: Bericht) -> str:
        soort = "groep" if b.chat_type == "groep" else "privé"
        context = ""
        if soort == "privé" and b.sleutel in self._eigenaar_chats():
            from . import proactief

            context = proactief.context_voor_antwoord(self.staat, self.nu())
        return f"{context}[{b.kanaal} · {_schoon(b.afzender)} · {soort}]\n{b.tekst.strip()}"

    def _vraag_model(self, b: Bericht, profiel: str) -> str:
        try:
            cwd, env, toegestaan = self._omgeving(profiel)
        except KoppelFout as e:
            self.log(f"brug: {e}")
            return "Er is iets mis met mijn installatie; de eigenaar moet even kijken."
        dag = self._dag()
        sessie = self.sessies.actief(b.sleutel, dag)
        prompt = self._prompt(b)
        start = self.nu()
        res = self.uitvoerder.uitvoeren(cwd=cwd, env=env, prompt=prompt, sessie=sessie, toegestaan=toegestaan)
        if res.fout and sessie:  # de lopende sessie bestaat niet meer: één keer schoon opnieuw
            self.sessies.wis(b.sleutel)
            res = self.uitvoerder.uitvoeren(cwd=cwd, env=env, prompt=prompt, sessie=None, toegestaan=toegestaan)
        duur = (self.nu() - start).total_seconds()
        self.log(f"brug: {b.sleutel} profiel={profiel} sessie={'ja' if sessie else 'nee'} "
                 f"{'fout: ' + res.fout if res.fout else 'ok'} {duur:.1f}s")
        if res.fout:
            return "Dat lukte even niet. Probeer het zo nog een keer."
        if res.sessie:
            self.sessies.bewaar(b.sleutel, res.sessie, dag)
        return res.tekst or "Daar heb ik geen antwoord op."
