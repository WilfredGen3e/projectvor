"""`vor check`: controleer de installatie. Per probleem één regel uitleg en de oplossing."""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import apply as apply_mod
from . import settings
from .template import TemplateError

OK, ERROR, WARNING, SKIPPED = "ok", "error", "let op", "skipped"


@dataclass
class Check:
    name: str
    status: str
    explanation: str = ""
    solution: str = ""


def claude_path() -> str | None:
    return shutil.which("claude") or next(
        (str(p) for p in [Path.home() / ".local" / "bin" / "claude"] if p.exists()), None
    )


def test_claude_login(claude: str, timeout: int = 90) -> tuple[bool, str]:
    """Stel een echte, korte testvraag op het goedkoopste model."""
    try:
        r = subprocess.run(
            [claude, "-p", "--model", "haiku", "Antwoord met precies het woord: ok"],
            capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    text = (r.stdout or "").strip()
    if r.returncode == 0 and "ok" in text.lower():
        return True, text
    return False, (r.stderr or text or f"exitcode {r.returncode}").strip().splitlines()[-1][:200]


def _env_reading(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def checks(config_path: Path, *, deep: bool = False, repo: Path | None = None) -> list[Check]:
    out: list[Check] = []

    # 1. vor.yaml
    try:
        inst = settings.load(config_path)
        out.append(Check("vor.yaml", OK, str(config_path.resolve())))
    except FileNotFoundError:
        out.append(Check("vor.yaml", ERROR, f"{config_path} ontbreekt", "draai `vor setup`"))
        return out
    except settings.InvalidSettings as e:
        for f in e.errors:
            out.append(Check("vor.yaml", ERROR, f, f"pas {config_path} aan of draai `vor setup`"))
        return out

    paths = inst["paths"]

    # 2. runtime bijgewerkt
    try:
        res = apply_mod.run_out(apply_mod.create_plan(inst, repo), dry=True)
        if res.changes:
            out.append(Check("runtime", ERROR, f"{res.changes} bestand(en) lopen achter op vor.yaml",
                                "draai `vor apply`"))
        else:
            out.append(Check("runtime", OK, paths["runtime"]))
    except TemplateError as e:
        out.append(Check("runtime", ERROR, f"sjabloon in de repo klopt niet: {e}", "werk de repo bij (git pull)"))
    except ValueError as e:
        out.append(Check("runtime", ERROR, str(e), "pas paden.runtime aan in vor.yaml"))

    # 3. brain
    brain = Path(paths["brain"])
    if not (brain / ".vor").is_dir():
        out.append(Check("brain", ERROR, f"{brain} is geen vor-brain", "draai `vor setup` (maakt de brain aan)"))
    else:
        mode = stat.S_IMODE(brain.stat().st_mode)
        if mode & 0o077:
            out.append(Check("brain", ERROR, f"{brain} is leesbaar voor anderen ({oct(mode)})", f"chmod 700 {brain}"))
        elif not (brain / ".git").exists():
            out.append(Check("brain", ERROR, f"{brain} is geen git-repo", f"git -C {brain} init"))
        else:
            out.append(Check("brain", OK, str(brain)))

    # 4. Claude Code
    claude = claude_path()
    if not claude:
        out.append(Check("claude", ERROR, "Claude Code niet gevonden",
                            "npm install --prefix ~/.local -g @anthropic-ai/claude-code"))
    elif deep:
        succeeded, notification = test_claude_login(claude)
        if succeeded:
            out.append(Check("claude-login", OK, "testvraag beantwoord"))
        else:
            out.append(Check("claude-login", ERROR, f"testvraag mislukt: {notification}", "start `claude` als deze gebruiker en log in met je abonnement"))
    else:
        out.append(Check("claude", OK, f"{claude} (login niet getest; gebruik --diep)"))

    # 5. geheimen
    env = Path(paths["env"])
    if not env.exists():
        status = ERROR if inst["proactive"]["telegram"] else SKIPPED
        out.append(Check("secrets", status, f"{env} ontbreekt", "draai `vor setup`" if status == ERROR else ""))
    else:
        mode = stat.S_IMODE(env.stat().st_mode)
        if mode & 0o077:
            out.append(Check("secrets", ERROR, f"{env} is leesbaar voor anderen ({oct(mode)})", f"chmod 600 {env}"))
        else:
            out.append(Check("secrets", OK, str(env)))
        if inst["proactive"]["telegram"]:
            try:
                values = _env_reading(env)
            except PermissionError:
                values = None
            if values is None:
                out.append(Check("telegram", WARNING, f"{env} niet leesbaar voor deze gebruiker"))
            elif not (values.get("TELEGRAM_BOT_TOKEN") and values.get("TELEGRAM_CHAT_ID")):
                out.append(Check("telegram", ERROR, "bot-token of chat-ID ontbreekt", "draai `vor setup`"))
            else:
                out.append(Check("telegram", OK, "token en chat-ID aanwezig"))

    # 5a. koppelingen chat → profiel
    out.extend(_link_checks(inst))

    # 5b. tijdzone en timer
    out.extend(_timezone_checks(inst, repo))

    # 5c. limieten van het abonnement (de mod vor-meter)
    out.extend(_limit_checks(inst))

    # 6. services
    if shutil.which("systemctl") and Path("/run/systemd/system").exists():
        def active(unit: str) -> bool:
            return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() == "active"

        if active("vor-agent.service"):   # de oude plugin-agent van vóór de brug (ADR 0007)
            out.append(Check("telegram", ERROR, "de oude vor-agent draait nog en leest dezelfde bot als de brug",
                                "sudo systemctl disable --now vor-agent.service"))
        expected = ["vor-sleep-phase.timer", "vor-watch.timer"]
        if inst["proactive"]["telegram"]:
            expected = ["vor-bridge.service", *expected, "vor-briefing.timer", "vor-evening-question.timer"]
        for unit in expected:
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
            if r.stdout.strip() == "active":
                out.append(Check(unit, OK))
            else:
                out.append(Check(unit, WARNING, f"niet actief ({r.stdout.strip() or 'unknown'})",
                                    f"vor units && sudo systemctl enable --now {unit}"))
    else:
        out.append(Check("services", SKIPPED, "geen systemd op dit systeem"))
    return out


def _link_checks(inst: dict) -> list[Check]:
    from .linking import OWNER, Links

    k = Links(inst["paths"]["state"], inst["profiles"].keys())
    data = k.snapshot()
    per_profile: dict[str, int] = {}
    for kp in data["links"].values():
        per_profile[kp["profile"]] = per_profile.get(kp["profile"], 0) + 1
    out: list[Check] = []
    unknown = sorted(set(per_profile) - {OWNER} - set(inst["profiles"]))
    if unknown:
        out.append(Check("links", WARNING,
                            f"chats hangen aan profiel(en) die niet meer in vor.yaml staan: {', '.join(unknown)}",
                            "vor profile unlink <profiel>"))
    if inst["proactive"]["telegram"]:
        if not per_profile.get(OWNER):
            out.append(Check("links", WARNING, "jouw eigen chat is nog niet gekoppeld aan `ik`",
                                "vor profile link-direct ik telegram:<jouw-chat-id>"))
        else:
            text = ", ".join(f"{p}: {n}" for p, n in sorted(per_profile.items()))
            out.append(Check("links", OK, text))
    if data["waiting"]:
        out.append(Check("linking", WARNING,
                            f"een chat wacht op akkoord voor '{data['waiting']['profile']}'",
                            f"vor profile approve {data['waiting']['code']}  (of: vor profile reject)"))
    return out


SYSTEMD_MAP = Path("/etc/systemd/system")


def _system_timezone() -> str | None:
    if shutil.which("timedatectl"):
        r = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    try:
        return Path("/etc/timezone").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _limit_checks(inst: dict) -> list[Check]:
    from . import limit

    measurement = limit.read(inst["paths"]["state"])
    if measurement is None:
        return [Check("limit", SKIPPED, "nog geen meting (komt na de eerste Claude-sessie met de meter)")]
    text = limit.summary(measurement)
    if limit.is_old(measurement):
        return [Check("limit", SKIPPED, f"{text} (meting is ouder dan 90 minuten)")]
    if limit.highest(measurement) >= 80:
        return [Check("limit", WARNING, text, "achtergrondwerk (slaapfase, leren) wacht liefst tot het venster reset")]
    return [Check("limit", OK, text)]


def _timezone_checks(inst: dict, repo: Path | None) -> list[Check]:
    out: list[Check] = []
    tz = inst["timezone"]
    system = _system_timezone()
    if system and system != tz:
        out.append(Check("timezone", WARNING,
                            f"vor.yaml zegt {tz}, deze machine staat op {system} (logboek en meldingen)",
                            f"sudo timedatectl set-timezone {tz}"))
    elif system:
        out.append(Check("timezone", OK, tz))
    installed = SYSTEMD_MAP / "vor-sleep-phase.timer"
    made = Path(inst["paths"]["runtime"]) / "systemd" / "vor-sleep-phase.timer"
    if installed.exists() and made.exists() and installed.read_text() != made.read_text():
        out.append(Check("sleep-phase-timer", WARNING, "de geïnstalleerde timer wijkt af van vor.yaml",
                            f"sudo cp {made} {installed} && sudo systemctl daemon-reload && "
                            "sudo systemctl restart vor-sleep-phase.timer"))
    return out


def show(items: list[Check], out=None) -> int:
    out = out or sys.stdout
    """Druk de controles af; geef 1 terug als er een fout is."""
    chars = {OK: "✓", ERROR: "✗", WARNING: "!", SKIPPED: "-"}
    for c in items:
        line = f"  {chars[c.status]} {c.name}"
        if c.explanation:
            line += f": {c.explanation}"
        print(line, file=out)
        if c.solution and c.status in (ERROR, WARNING):
            print(f"      → {c.solution}", file=out)
    errors = sum(c.status == ERROR for c in items)
    print("Alles in orde." if not errors else f"{errors} probleem/problemen gevonden.", file=out)
    return 1 if errors else 0


def env_reading(path: Path) -> dict[str, str]:
    return _env_reading(path) if path.exists() else {}

