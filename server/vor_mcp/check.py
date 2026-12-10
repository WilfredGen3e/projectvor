"""`vor check`: controleer de installatie. Per probleem één regel uitleg en de oplossing."""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import apply as apply_mod
from . import instellingen
from .sjabloon import SjabloonFout

OK, FOUT, WAARSCHUWING, OVERGESLAGEN = "ok", "fout", "let op", "overgeslagen"


@dataclass
class Controle:
    naam: str
    status: str
    uitleg: str = ""
    oplossing: str = ""


def claude_pad() -> str | None:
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
    tekst = (r.stdout or "").strip()
    if r.returncode == 0 and "ok" in tekst.lower():
        return True, tekst
    return False, (r.stderr or tekst or f"exitcode {r.returncode}").strip().splitlines()[-1][:200]


def _env_lezen(pad: Path) -> dict[str, str]:
    uit: dict[str, str] = {}
    for regel in pad.read_text(encoding="utf-8").splitlines():
        regel = regel.strip()
        if regel and not regel.startswith("#") and "=" in regel:
            k, v = regel.split("=", 1)
            uit[k.strip()] = v.strip()
    return uit


def controles(config_pad: Path, *, diep: bool = False, repo: Path | None = None) -> list[Controle]:
    uit: list[Controle] = []

    # 1. vor.yaml
    try:
        inst = instellingen.laad(config_pad)
        uit.append(Controle("vor.yaml", OK, str(config_pad.resolve())))
    except FileNotFoundError:
        uit.append(Controle("vor.yaml", FOUT, f"{config_pad} ontbreekt", "draai `vor setup`"))
        return uit
    except instellingen.OngeldigeInstellingen as e:
        for f in e.fouten:
            uit.append(Controle("vor.yaml", FOUT, f, f"pas {config_pad} aan of draai `vor setup`"))
        return uit

    paden = inst["paden"]

    # 2. runtime bijgewerkt
    try:
        res = apply_mod.voer_uit(apply_mod.maak_plan(inst, repo), droog=True)
        if res.wijzigingen:
            uit.append(Controle("runtime", FOUT, f"{res.wijzigingen} bestand(en) lopen achter op vor.yaml",
                                "draai `vor apply`"))
        else:
            uit.append(Controle("runtime", OK, paden["runtime"]))
    except SjabloonFout as e:
        uit.append(Controle("runtime", FOUT, f"sjabloon in de repo klopt niet: {e}", "werk de repo bij (git pull)"))
    except ValueError as e:
        uit.append(Controle("runtime", FOUT, str(e), "pas paden.runtime aan in vor.yaml"))

    # 3. brain
    brain = Path(paden["brain"])
    if not (brain / ".vor").is_dir():
        uit.append(Controle("brain", FOUT, f"{brain} is geen vor-brain", "draai `vor setup` (maakt de brain aan)"))
    else:
        modus = stat.S_IMODE(brain.stat().st_mode)
        if modus & 0o077:
            uit.append(Controle("brain", FOUT, f"{brain} is leesbaar voor anderen ({oct(modus)})", f"chmod 700 {brain}"))
        elif not (brain / ".git").exists():
            uit.append(Controle("brain", FOUT, f"{brain} is geen git-repo", f"git -C {brain} init"))
        else:
            uit.append(Controle("brain", OK, str(brain)))

    # 4. Claude Code
    claude = claude_pad()
    if not claude:
        uit.append(Controle("claude", FOUT, "Claude Code niet gevonden",
                            "npm install --prefix ~/.local -g @anthropic-ai/claude-code"))
    elif diep:
        gelukt, melding = test_claude_login(claude)
        if gelukt:
            uit.append(Controle("claude-login", OK, "testvraag beantwoord"))
        else:
            uit.append(Controle("claude-login", FOUT, f"testvraag mislukt: {melding}", "start `claude` als deze gebruiker en log in met je abonnement"))
    else:
        uit.append(Controle("claude", OK, f"{claude} (login niet getest; gebruik --diep)"))

    # 5. geheimen
    env = Path(paden["env"])
    if not env.exists():
        status = FOUT if inst["proactief"]["telegram"] else OVERGESLAGEN
        uit.append(Controle("geheimen", status, f"{env} ontbreekt", "draai `vor setup`" if status == FOUT else ""))
    else:
        modus = stat.S_IMODE(env.stat().st_mode)
        if modus & 0o077:
            uit.append(Controle("geheimen", FOUT, f"{env} is leesbaar voor anderen ({oct(modus)})", f"chmod 600 {env}"))
        else:
            uit.append(Controle("geheimen", OK, str(env)))
        if inst["proactief"]["telegram"]:
            try:
                waarden = _env_lezen(env)
            except PermissionError:
                waarden = None
            if waarden is None:
                uit.append(Controle("telegram", WAARSCHUWING, f"{env} niet leesbaar voor deze gebruiker"))
            elif not (waarden.get("TELEGRAM_BOT_TOKEN") and waarden.get("TELEGRAM_CHAT_ID")):
                uit.append(Controle("telegram", FOUT, "bot-token of chat-ID ontbreekt", "draai `vor setup`"))
            else:
                uit.append(Controle("telegram", OK, "token en chat-ID aanwezig"))

    # 5a. koppelingen chat → profiel
    uit.extend(_koppel_controles(inst))

    # 5b. tijdzone en timer
    uit.extend(_tijdzone_controles(inst, repo))

    # 5c. limieten van het abonnement (de mod vor-meter)
    uit.extend(_limiet_controles(inst))

    # 6. services
    if shutil.which("systemctl") and Path("/run/systemd/system").exists():
        def actief(unit: str) -> bool:
            return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() == "active"

        if actief("vor-agent.service"):   # de oude plugin-agent van vóór de brug (ADR 0007)
            uit.append(Controle("telegram", FOUT, "de oude vor-agent draait nog en leest dezelfde bot als de brug",
                                "sudo systemctl disable --now vor-agent.service"))
        verwacht = ["vor-slaapfase.timer", "vor-waak.timer"]
        if inst["proactief"]["telegram"]:
            verwacht = ["vor-brug.service", *verwacht, "vor-briefing.timer", "vor-avondvraag.timer"]
        for unit in verwacht:
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
            if r.stdout.strip() == "active":
                uit.append(Controle(unit, OK))
            else:
                uit.append(Controle(unit, WAARSCHUWING, f"niet actief ({r.stdout.strip() or 'onbekend'})",
                                    f"vor units && sudo systemctl enable --now {unit}"))
    else:
        uit.append(Controle("services", OVERGESLAGEN, "geen systemd op dit systeem"))
    return uit


def _koppel_controles(inst: dict) -> list[Controle]:
    from .koppelen import EIGENAAR, Koppelingen

    k = Koppelingen(inst["paden"]["staat"], inst["profielen"].keys())
    data = k.momentopname()
    per_profiel: dict[str, int] = {}
    for kp in data["koppelingen"].values():
        per_profiel[kp["profiel"]] = per_profiel.get(kp["profiel"], 0) + 1
    uit: list[Controle] = []
    onbekend = sorted(set(per_profiel) - {EIGENAAR} - set(inst["profielen"]))
    if onbekend:
        uit.append(Controle("koppelingen", WAARSCHUWING,
                            f"chats hangen aan profiel(en) die niet meer in vor.yaml staan: {', '.join(onbekend)}",
                            "vor profiel loskoppel <profiel>"))
    if inst["proactief"]["telegram"]:
        if not per_profiel.get(EIGENAAR):
            uit.append(Controle("koppelingen", WAARSCHUWING, "jouw eigen chat is nog niet gekoppeld aan `ik`",
                                "vor profiel koppel-direct ik telegram:<jouw-chat-id>"))
        else:
            tekst = ", ".join(f"{p}: {n}" for p, n in sorted(per_profiel.items()))
            uit.append(Controle("koppelingen", OK, tekst))
    if data["wachtend"]:
        uit.append(Controle("koppelen", WAARSCHUWING,
                            f"een chat wacht op akkoord voor '{data['wachtend']['profiel']}'",
                            f"vor profiel akkoord {data['wachtend']['code']}  (of: vor profiel afwijzen)"))
    return uit


SYSTEMD_MAP = Path("/etc/systemd/system")


def _systeem_tijdzone() -> str | None:
    if shutil.which("timedatectl"):
        r = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    try:
        return Path("/etc/timezone").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def _limiet_controles(inst: dict) -> list[Controle]:
    from . import limiet

    meting = limiet.lees(inst["paden"]["staat"])
    if meting is None:
        return [Controle("limiet", OVERGESLAGEN, "nog geen meting (komt na de eerste Claude-sessie met de meter)")]
    tekst = limiet.samenvatting(meting)
    if limiet.is_oud(meting):
        return [Controle("limiet", OVERGESLAGEN, f"{tekst} (meting is ouder dan 90 minuten)")]
    if limiet.hoogste(meting) >= 80:
        return [Controle("limiet", WAARSCHUWING, tekst, "achtergrondwerk (slaapfase, leren) wacht liefst tot het venster reset")]
    return [Controle("limiet", OK, tekst)]


def _tijdzone_controles(inst: dict, repo: Path | None) -> list[Controle]:
    uit: list[Controle] = []
    tz = inst["tijdzone"]
    systeem = _systeem_tijdzone()
    if systeem and systeem != tz:
        uit.append(Controle("tijdzone", WAARSCHUWING,
                            f"vor.yaml zegt {tz}, deze machine staat op {systeem} (logboek en meldingen)",
                            f"sudo timedatectl set-timezone {tz}"))
    elif systeem:
        uit.append(Controle("tijdzone", OK, tz))
    geinstalleerd = SYSTEMD_MAP / "vor-slaapfase.timer"
    gemaakt = Path(inst["paden"]["runtime"]) / "systemd" / "vor-slaapfase.timer"
    if geinstalleerd.exists() and gemaakt.exists() and geinstalleerd.read_text() != gemaakt.read_text():
        uit.append(Controle("slaapfase-timer", WAARSCHUWING, "de geïnstalleerde timer wijkt af van vor.yaml",
                            f"sudo cp {gemaakt} {geinstalleerd} && sudo systemctl daemon-reload && "
                            "sudo systemctl restart vor-slaapfase.timer"))
    return uit


def toon(lijst: list[Controle], uit=None) -> int:
    uit = uit or sys.stdout
    """Druk de controles af; geef 1 terug als er een fout is."""
    tekens = {OK: "✓", FOUT: "✗", WAARSCHUWING: "!", OVERGESLAGEN: "-"}
    for c in lijst:
        regel = f"  {tekens[c.status]} {c.naam}"
        if c.uitleg:
            regel += f": {c.uitleg}"
        print(regel, file=uit)
        if c.oplossing and c.status in (FOUT, WAARSCHUWING):
            print(f"      → {c.oplossing}", file=uit)
    fouten = sum(c.status == FOUT for c in lijst)
    print("Alles in orde." if not fouten else f"{fouten} probleem/problemen gevonden.", file=uit)
    return 1 if fouten else 0


def env_lezen(pad: Path) -> dict[str, str]:
    return _env_lezen(pad) if pad.exists() else {}

