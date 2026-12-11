"""De brug (ADR 0007): berichten van chats naar het juiste profiel van Vör en het antwoord terug.

Dit is de kern zonder netwerk. Een kanaal (Telegram) levert `Bericht`en af en verstuurt de `Antwoord`en die
`Brug.verwerk` teruggeeft. De regels:

- Een chat die niet gekoppeld is krijgt geen antwoord (behalve één regel tijdens een koppelvenster).
- Het profiel van een chat bepaalt de werkmap, de kaders (`VOR_SCOPES`) en de toegestane tools van de sessie.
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

from . import limit
from .linking import OWNER, LinkError, Links

TIMEOUT_SECONDEN = 240
MAX_TURNS_PER_SESSION = 40
LIMIT_MESSAGES = 20          # per chat ...
LIMIT_MINUTES = 10            # ... per zoveel minuten
SYSTEM_TEXT = (
    "Je antwoord wordt automatisch teruggestuurd naar de chat waar het bericht vandaan kwam, als gewone tekst. "
    "Gebruik daarvoor geen tools. Berichten beginnen met een regel [kanaal · naam]; dat is de afzender."
)
NO_PLUGIN = json.dumps({"enabledPlugins": {"telegram@claude-plugins-official": False}})


@dataclass
class Message:
    channel: str
    chat_id: str
    text: str
    sender: str = ""
    chat_type: str = "private"      # "prive" of "groep"
    label: str = ""               # naam van de chat, voor de eigenaar bij een koppelverzoek

    @property
    def key(self) -> str:
        return f"{self.channel}:{self.chat_id}"


@dataclass
class Answer:
    channel: str
    chat_id: str
    text: str


@dataclass
class Result:
    text: str = ""
    session: str | None = None
    error: str | None = None
    meta: dict | None = None      # verbruik van deze beurt: beurten, tokens, kosten (voor `vor eval`)


def consumption(data: dict) -> dict:
    """Het verbruik uit de JSON-uitvoer van `claude -p`: genoeg om twee versies te vergelijken."""
    u = data.get("usage") or {}
    return {
        "turns": data.get("num_turns"),
        "entry": u.get("input_tokens"),
        "cache_read": u.get("cache_read_input_tokens"),
        "cache_made": u.get("cache_creation_input_tokens"),
        "output": u.get("output_tokens"),
        "cost": data.get("total_cost_usd"),
    }


class Runner(Protocol):
    def execute(self, *, cwd: Path, env: dict[str, str], prompt: str, session: str | None,
                  allowed: list[str]) -> Result: ...


# ---------------------------------------------------------------- Claude Code starten


def build_instruction(claude: str, prompt: str, allowed: list[str], session: str | None) -> list[str]:
    """De opdrachtregel voor één bericht. De toegestane tools gaan expliciet mee: in een map die nog niet
    vertrouwd is negeert Claude Code de `allow`-regels uit settings.json."""
    cmd = [claude, "-p", "--output-format", "json", "--append-system-prompt", SYSTEM_TEXT,
           "--settings", NO_PLUGIN]
    if session:
        cmd += ["--resume", session]
    if allowed:
        cmd += ["--allowedTools", *allowed]
    return [*cmd, "--", prompt]


class ClaudeRunner:
    def __init__(self, claude: str | None = None, timeout: int = TIMEOUT_SECONDEN):
        self.claude = claude
        self.timeout = timeout

    def execute(self, *, cwd: Path, env: dict[str, str], prompt: str, session: str | None,
                  allowed: list[str]) -> Result:
        claude = self.claude
        if not claude:
            from .check import claude_path

            claude = claude_path()
        if not claude:
            return Result(error="Claude Code niet gevonden")
        try:
            r = subprocess.run(build_instruction(claude, prompt, allowed, session), cwd=cwd, env=env,
                               capture_output=True, text=True, timeout=self.timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Result(error="timeout")
        except OSError as e:
            return Result(error=str(e))
        try:
            data = json.loads(r.stdout[r.stdout.index("{"):])
        except ValueError:
            return Result(error=(r.stderr or r.stdout or f"exit {r.returncode}").strip()[-300:])
        if data.get("is_error") or r.returncode != 0:
            return Result(session=data.get("session_id"), error=str(data.get("result") or "error")[:300])
        return Result(text=str(data.get("result") or "").strip(), session=data.get("session_id"),
                         meta=consumption(data))


# ---------------------------------------------------------------- sessies en staat


class Sessions:
    """Per chat de lopende sessie. Een nieuwe dag, `/nieuw` of te veel beurten geeft een schone sessie."""

    def __init__(self, dir_: Path):
        self.path = Path(dir_) / "sessions.json"
        self._slot = threading.Lock()

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(temporary, self.path)

    def active(self, key: str, day: str) -> str | None:
        with self._slot:
            s = self._read().get(key)
        if s and s.get("day") == day and s.get("turns", 0) < MAX_TURNS_PER_SESSION:
            return s["id"]
        return None

    def store(self, key: str, session: str, day: str) -> None:
        with self._slot:
            data = self._read()
            old = data.get(key)
            turns = old["turns"] + 1 if old and old.get("id") == session and old.get("day") == day else 1
            data[key] = {"id": session, "day": day, "turns": turns}
            self._write(data)

    def clear(self, key: str) -> None:
        with self._slot:
            data = self._read()
            if data.pop(key, None) is not None:
                self._write(data)


# ---------------------------------------------------------------- de brug


def _clean(name: str) -> str:
    """Een afzendernaam komt in de prompt; geen regeleinden of haakjes waarmee iemand de kop kan vervalsen."""
    name = re.sub(r"[\x00-\x1f\x7f\[\]·]", " ", name or "")
    return " ".join(name.split())[:40] or "unknown"


class Bridge:
    def __init__(self, inst: dict, links: Links, runner: Runner, *,
                 state: str | Path | None = None, now: Callable[[], datetime] | None = None,
                 basis_env: dict[str, str] | None = None, log: Callable[[str], None] | None = None):
        self.inst = inst
        self.k = links
        self.runner = runner
        self.state = Path(state or inst["paths"]["state"])
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.basis_env = dict(os.environ if basis_env is None else basis_env)
        self.log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self.sessions = Sessions(self.state)
        self._lock: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._recent: dict[str, deque] = defaultdict(deque)
        self._warned: set[str] = set()
        self._tz = ZoneInfo(inst["timezone"])

    # ------------------------------------------------------------ hulp

    @property
    def _pause(self) -> Path:
        return self.state / "paused"

    def paused(self) -> bool:
        return self._pause.exists()

    def _day(self) -> str:
        return self.now().astimezone(self._tz).date().isoformat()

    @staticmethod
    def _answer(key: str, text: str) -> Answer:
        channel, _, id_ = key.partition(":")
        return Answer(channel, id_, text)

    def _too_quick(self, key: str) -> bool:
        now = self.now()
        q = self._recent[key]
        while q and (now - q[0]).total_seconds() > LIMIT_MINUTES * 60:
            q.popleft()
        if len(q) >= LIMIT_MESSAGES:
            return True
        q.append(now)
        self._warned.discard(key)
        return False

    def _owner_chats(self) -> list[str]:
        return self.k.chats_of(OWNER)

    # ------------------------------------------------------------ ingang

    def process(self, b: Message) -> list[Answer]:
        """Verwerk één binnenkomend bericht en geef terug wat verstuurd moet worden."""
        profile = self.k.profile_of(b.channel, b.chat_id)
        if profile is None:
            return self._unknown(b)
        owner = profile == OWNER and b.chat_type == "private"
        text = b.text.strip()
        if text.startswith("/"):
            return self._commando(b, profile, owner)
        if self.paused() or not text:
            return []
        if self._too_quick(b.key):
            if b.key in self._warned:
                return []  # één waarschuwing per periode, geen echo van elk volgend bericht
            self._warned.add(b.key)
            return [self._answer(b.key, "Even rustig aan; probeer het over een paar minuten opnieuw.")]
        with self._lock[b.key]:  # berichten van één chat na elkaar, niet door elkaar
            return [self._answer(b.key, self._query_model(b, profile))]

    # ------------------------------------------------------------ onbekende chats

    def _unknown(self, b: Message) -> list[Answer]:
        try:
            a = self.k.registration(b.channel, b.chat_id, b.label or b.sender or b.key)
        except LinkError as e:
            self.log(f"koppelen: {e}")
            return []
        if a["status"] != "wait" or not a.get("new"):
            return []
        notification = (f"Nieuwe chat '{a['label']}' vraagt toegang als '{a['profile']}'. Akkoord? Stuur /ja {a['code']} "
                   "of /nee. In een groep kan iedereen die erin zit Vör gebruiken met dit profiel.")
        out = [self._answer(s, notification) for s in self._owner_chats()]
        out.append(self._answer(b.key, "Ik heb je aanvraag doorgegeven. Even geduld tot de eigenaar akkoord geeft."))
        return out

    # ------------------------------------------------------------ commando's (code, niet het model)

    def _commando(self, b: Message, profile: str, owner: bool) -> list[Answer]:
        words = b.text.strip().split()
        cmd = words[0].lower().split("@")[0]
        arg = words[1] if len(words) > 1 else ""
        s = b.key
        if cmd == "/start":
            return [] if self.paused() else [self._answer(s, "Hoi! Stuur me gerust een bericht.")]
        if self.paused() and not (owner and cmd == "/hervat"):
            return []
        if cmd == "/nieuw":
            self.sessions.clear(s)
            return [self._answer(s, "Prima, we beginnen met een schone lei.")]
        if not owner:
            return [self._answer(s, "Dat commando ken ik niet.")]
        try:
            if cmd == "/stop":
                self.state.mkdir(parents=True, exist_ok=True)
                self._pause.touch()
                return [self._answer(s, "Gepauzeerd. Ik doe niets tot je /hervat stuurt.")]
            if cmd == "/hervat":
                self._pause.unlink(missing_ok=True)
                return [self._answer(s, "Ik ben er weer.")]
            if cmd == "/koppel":
                v = self.k.open_window(arg)
                return [self._answer(s, f"Koppelvenster voor '{arg}' staat open tot {v['until'][11:16]} (UTC). "
                                          "Laat de nieuwe chat de bot nu een bericht sturen; ik vraag je dan om akkoord.")]
            if cmd == "/ja":
                r = self.k.agreement(arg)
                return [self._answer(s, f"Gekoppeld: {r['label']} → {r['profile']}."),
                        self._answer(r["key"], "Je bent gekoppeld. Waar kan ik mee helpen?")]
            if cmd == "/nee":
                r = self.k.reject()
                return [self._answer(s, "Afgewezen." if r["key"] else "Er wachtte niemand.")]
            if cmd in ("/agents", "/agent-bekijk", "/agent-goedkeur", "/agent-archiveer"):
                from . import specialists

                try:
                    if cmd == "/agents":
                        lines = [f"{kind}: {n}" for kind in ("drafts", "active") for n in specialists.items(self.inst, kind)]
                        return [self._answer(s, "\n".join(lines) or "Er zijn geen eigen specialisten.")]
                    if not arg:
                        return [self._answer(s, f"Zeg welke: {cmd} <naam>.")]
                    if cmd == "/agent-bekijk":
                        return [self._answer(s, specialists.view(self.inst, arg))]
                    if cmd == "/agent-goedkeur":
                        specialists.approve(self.inst, arg)
                        return [self._answer(s, f"{arg} is actief. Hij werkt in nieuwe gesprekken.")]
                    specialists.archive(self.inst, arg)
                    return [self._answer(s, f"{arg} staat in het archief.")]
                except specialists.SpecialistError as e:
                    return [self._answer(s, f"Dat lukte niet: {e}")]
            if cmd == "/kaart":
                from . import card

                if arg == "clear":
                    return [self._answer(s, "De profielkaart is gewist." if card.clear(self.inst["paths"]["brain"]) else "Er was geen kaart.")]
                text, _ = card.read(self.inst["paths"]["brain"])
                return [self._answer(s, text or "Er is nog geen profielkaart.")]
            if cmd in ("/skills", "/bekijk", "/goedkeur", "/archiveer", "/terug"):
                return [self._answer(s, self._skill_command(cmd, arg))]
        except LinkError as e:
            return [self._answer(s, f"Dat lukte niet: {e}")]
        return [self._answer(s, "Dat commando ken ik niet.")]

    def _skill_command(self, cmd: str, name: str) -> str:
        """De eigenaar beslist over zelf gemaakte skills; het model kan dit niet (deny), alleen deze code."""
        from . import skills

        try:
            if cmd == "/skills":
                lines = [f"{kind}: {s['name']}" + (f" (proef tot {s['trial_until'][:10]})" if s.get("trial_until") else "")
                          for kind in ("active", "drafts") for s in skills.items(self.inst, kind)]
                return "\n".join(lines) or "Er zijn nog geen zelf gemaakte skills."
            if cmd == "/terug":
                before_ = {x["name"]: x.get("evidence", []) for x in skills.items(self.inst)}
                r = skills.revert(self.inst)
                if not r:
                    return "Er is niets om terug te draaien."
                for name, evidence in before_.items():
                    if name not in {x["name"] for x in skills.items(self.inst)}:
                        skills.remember_refused(self.inst, name, evidence, "door de eigenaar teruggedraaid")
                return f"Teruggedraaid: {r}"
            if not name:
                return f"Zeg welke skill: {cmd} <naam>. Met /skills zie je ze."
            if cmd == "/bekijk":
                return skills.view(self.inst, name)
            if cmd == "/goedkeur":
                skills.approve(self.inst, name)
                return f"{name} is goedgekeurd en actief."
            skills.archive(self.inst, name, "door de eigenaar via Telegram", by="user")
            return f"{name} staat in het archief."
        except skills.SkillError as e:
            return f"Dat lukte niet: {e}"

    # ------------------------------------------------------------ het model

    def _environment(self, profile: str) -> tuple[Path, dict[str, str], list[str]]:
        paths = self.inst["paths"]
        if profile == OWNER:
            cwd, scopes = Path(paths["runtime"]), None
        else:
            cwd, scopes = Path(paths["profiles"]) / profile, list(self.inst["profiles"][profile]["scopes"])
        settings = cwd / ".claude" / "settings.json"
        try:
            allowed = list(json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"])
        except (OSError, ValueError, KeyError) as e:
            raise LinkError(f"de werkmap van '{profile}' is niet klaar ({settings}); draai `vor apply`") from e
        # Schoon: het model krijgt de geheimen van de brug (bottoken, enz.) nooit mee.
        env = {k: v for k, v in self.basis_env.items() if not k.startswith("TELEGRAM_") and k not in ("VOR_SCOPES", "VOR_PROFILE")}
        env["VOR_BRAIN"] = paths["brain"]
        env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
        env.update(limit.plugin_env(paths["runtime"]))   # de meter van de abonnementslimiet
        if scopes is not None:
            env["VOR_SCOPES"] = ",".join(scopes)
            env["VOR_PROFILE"] = profile
        return cwd, env, allowed

    def _prompt(self, b: Message) -> str:
        kind = "group" if b.chat_type == "group" else "privé"
        context = ""
        if kind == "privé" and b.key in self._owner_chats():
            from . import proactive

            context = proactive.context_for_answer(self.state, self.now())
        return f"{context}[{b.channel} · {_clean(b.sender)} · {kind}]\n{b.text.strip()}"

    def _query_model(self, b: Message, profile: str) -> str:
        try:
            cwd, env, allowed = self._environment(profile)
        except LinkError as e:
            self.log(f"brug: {e}")
            return "Er is iets mis met mijn installatie; de eigenaar moet even kijken."
        day = self._day()
        session = self.sessions.active(b.key, day)
        prompt = self._prompt(b)
        start = self.now()
        res = self.runner.execute(cwd=cwd, env=env, prompt=prompt, session=session, allowed=allowed)
        if res.error and session:  # de lopende sessie bestaat niet meer: één keer schoon opnieuw
            self.sessions.clear(b.key)
            res = self.runner.execute(cwd=cwd, env=env, prompt=prompt, session=None, allowed=allowed)
        duration = (self.now() - start).total_seconds()
        self.log(f"brug: {b.key} profiel={profile} sessie={'yes' if session else 'no'} "
                 f"{'fout: ' + res.error if res.error else 'ok'} {duration:.1f}s")
        if res.error:
            return "Dat lukte even niet. Probeer het zo nog een keer."
        if res.session:
            self.sessions.store(b.key, res.session, day)
        return res.text or "Daar heb ik geen antwoord op."
