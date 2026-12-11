"""`vor setup`: de wizard. Eerst Claude, dan de instellingen, dan apply en check.

Uitgangspunten (PRD §8): eerst testen of Claude werkt; snel of uitgebreid; een bestaande installatie wordt
behouden, nagelopen of (met back-up) opnieuw opgezet, nooit stil gewist; geheimen worden onzichtbaar
ingevoerd; `--non-interactive` voor scripts.
"""

from __future__ import annotations

import copy
import getpass
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import apply as apply_mod
from . import check as check_mod
from . import settings

ABOUT = """
  Vör  /vœːr/  ("veur", als in deur)
  zn. v. — Oudnoors Vǫr, "de zorgvuldige"

  1. In de Noorse mythologie: godin van wijsheid. Volgens de
     Proza-Edda zo wijs en onderzoekend dat niets voor haar
     verborgen blijft.
  2. Een persoonlijke assistent met een eigen geheugen, die
     onthoudt wat jij vertelt, verbanden legt en elke nacht
     een beetje wijzer wordt.

  Ook geschreven: Vor (bestandsnamen, hostnaam).
"""


class Aborted(Exception):
    pass


class Asker:
    """Alle interactie op één plek, zodat de wizard te testen is."""

    def __init__(
        self,
        entry: Callable[[str], str] = input,
        secret: Callable[[str], str] = getpass.getpass,
        out: Callable[[str], None] = print,
    ):
        self._entry, self._secret, self.say = entry, secret, out

    def _read(self, prompt: str) -> str:
        try:
            return self._entry(prompt).strip()
        except EOFError as e:
            raise Aborted from e

    def text(self, query: str, default: str = "", *, required: bool = False) -> str:
        while True:
            hint = f" [{default}]" if default else ""
            answer = self._read(f"{query}{hint}: ") or default
            if answer or not required:
                return answer
            self.say("  Dit veld is verplicht.")

    def yn(self, query: str, default: bool) -> bool:
        while True:
            answer = self._read(f"{query} [{'J/n' if default else 'j/N'}]: ").lower()
            if not answer:
                return default
            if answer in ("j", "yes", "y", "yes"):
                return True
            if answer in ("n", "no", "no"):
                return False
            self.say("  Antwoord met j of n.")

    def choice(self, query: str, options: list[str], default: str) -> str:
        self.say(query)
        for i, option in enumerate(options, 1):
            self.say(f"  {i}. {option}{'  (huidig)' if option == default else ''}")
        while True:
            answer = self._read(f"Keuze [{options.index(default) + 1 if default in options else 1}]: ")
            if not answer:
                return default if default in options else options[0]
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return options[int(answer) - 1]
            self.say(f"  Kies 1 t/m {len(options)}.")

    def secret(self, query: str, present: bool) -> str | None:
        """Onzichtbare invoer. Leeg = bestaande waarde houden (None)."""
        hint = " (leeg laten = huidige houden)" if present else ""
        try:
            answer = self._secret(f"{query}{hint}: ").strip()
        except EOFError as e:
            raise Aborted from e
        return answer or None

    def time(self, query: str, default: str) -> str:
        while True:
            answer = self.text(query, default)
            if re.match(r"^([01]\d|2[0-3]):[0-5]\d$", answer):
                return answer
            self.say("  Gebruik UU:MM, bijvoorbeeld 07:00.")


# ---------------------------------------------------------------- Claude


def step_claude(v: Asker) -> bool:
    """Controleer of Claude Code werkt met het abonnement. Geeft True als het werkt."""
    v.say("\n1. Claude")
    claude = check_mod.claude_path()
    if not claude:
        v.say("  Claude Code is niet gevonden. Installeer het als deze gebruiker:")
        v.say("    npm install --prefix ~/.local -g @anthropic-ai/claude-code")
        return False
    v.say("  Testvraag sturen (kan een halve minuut duren)…")
    succeeded, notification = check_mod.test_claude_login(claude)
    if succeeded:
        v.say("  ✓ Claude werkt.")
        return True
    v.say(f"  ✗ Claude antwoordt niet: {notification}")
    if v.yn("  Nu inloggen met je abonnement? (Claude start; log in en sluit af met /exit)", True):
        subprocess.run([claude])
        succeeded, notification = check_mod.test_claude_login(claude)
        v.say("  ✓ Claude werkt." if succeeded else f"  ✗ Nog steeds niet: {notification}")
    return succeeded


# ---------------------------------------------------------------- vragen


def questions(v: Asker, current: dict, *, extended: bool) -> dict:
    inst = copy.deepcopy(current)
    v.say("\n2. Over jou")
    inst["name"] = v.text("  Hoe mag Vör je noemen?", current["name"], required=True)
    inst["language"] = v.text("  In welke taal praat Vör met je?", current["language"], required=True)
    while True:
        inst["timezone"] = v.text("  Tijdzone (voor de slaapfase en meldingen)", current["timezone"], required=True)
        if not any(f.startswith("timezone") for f in settings.check(inst)):
            break
        v.say("  Die tijdzone ken ik niet; probeer bijv. Europe/Amsterdam.")

    if extended:
        inst["units"] = v.text("  Eenheden en notatie", current["units"], required=True)
        inst["about_user"] = v.text(
            "  Eén zin over jezelf, zodat Vör het juiste niveau kiest (optioneel)", current["about_user"]
        )
        v.say("\n3. Persoonlijkheid")
        inst["show"] = v.choice("  Toon:", settings.SHOW_OPTIONS, current["show"])
        inst["pushback"] = v.choice(
            "  Wanneer mag Vör je tegenspreken?", settings.PUSHBACK_OPTIONS, current["pushback"]
        )
        w = current["workflow"]
        inst["workflow"] = {
            "step_by_step": v.yn("  Uitleg stap voor stap (één stap, dan wachten op \"gedaan\")?", w["step_by_step"]),
            "honest_about_uncertainty": v.yn("  Eerlijk zeggen als hij iets niet zeker weet?", w["honest_about_uncertainty"]),
            "make_connections": v.yn("  Uit zichzelf verbanden leggen met eerdere gesprekken?", w["make_connections"]),
            "evening_layout": v.yn("  Grote dingen opknippen in stukken van één avond?", w["evening_layout"]),
        }
        v.say("\n4. Geheugen")
        while True:
            text = v.text("  Kaders (onderwerpsgebieden), gescheiden door komma's", ", ".join(current["scopes"]))
            scopes = [k.strip().lower().replace(" ", "_") for k in text.split(",") if k.strip()]
            error = [k for k in scopes if not re.match(r"^[a-z][a-z0-9_]{0,39}$", k)]
            if scopes and not error:
                inst["scopes"] = scopes
                break
            v.say("  Gebruik korte namen met letters, cijfers en _, bijvoorbeeld: gezin, homelab")
        inst["profiles"] = query_profiles(v, inst)

    v.say("\n5. Telegram" if extended else "\n3. Telegram")
    pro = copy.deepcopy(current["proactive"])
    pro["telegram"] = v.yn("  Wil je Vör via Telegram berichten laten sturen?", pro["telegram"])
    if extended and pro["telegram"]:
        pro["briefing"] = v.time("  Tijd van de ochtendbriefing", pro["briefing"])
        pro["quiet_hours"] = [v.time("  Stilte vanaf", pro["quiet_hours"][0]), v.time("  Stilte tot", pro["quiet_hours"][1])]
        while True:
            m = v.text("  Maximaal aantal berichten per dag", str(pro["max_messages_per_day"]))
            if m.isdigit() and 0 <= int(m) <= 20:
                pro["max_messages_per_day"] = int(m)
                break
            v.say("  Kies 0 t/m 20.")
    inst["proactive"] = pro

    if extended:
        v.say("\n6. Paden")
        for key, query in (("brain", "Geheugen (brain)"), ("runtime", "Werkmap van Vör"), ("env", "Secrets")):
            while True:
                path = v.text(f"  {query}", current["paths"][key])
                if path.startswith("/"):
                    inst["paths"][key] = path
                    break
                v.say("  Gebruik een absoluut pad.")
    return inst


def query_profiles(v: Asker, inst: dict) -> dict:
    """Extra profielen naast jezelf, bijvoorbeeld voor het gezin. Elk ziet alleen de kaders die je kiest."""
    profiles = copy.deepcopy(inst.get("profiles") or {})
    if profiles:
        v.say("  Bestaande profielen: " + ", ".join(f"{k} ({', '.join(p['scopes'])})" for k, p in profiles.items()))
    while v.yn("  Wil je een extra profiel toevoegen (bijvoorbeeld voor het gezin)? Dat ziet alleen de kaders die je kiest",
               False):
        while True:
            key = v.text("  Korte naam van het profiel (bijv. gezin)", "").strip().lower()
            if not re.match(r"^[a-z][a-z0-9_]{0,29}$", key) or key == "me":
                v.say("  Gebruik een korte naam met kleine letters, cijfers en _ (niet 'ik').")
            elif key in profiles:
                v.say("  Die naam bestaat al.")
            else:
                break
        name = v.text("  Hoe spreekt Vör dit profiel aan?", key.capitalize(), required=True)
        while True:
            text = v.text(f"  Welke kaders mag dit profiel zien? Kies uit: {', '.join(inst['scopes'])}", "")
            chosen = [k.strip() for k in text.split(",") if k.strip()]
            if chosen and all(k in inst["scopes"] for k in chosen):
                break
            v.say("  Kies minstens één kader uit de lijst.")
        profiles[key] = {"name": name, "scopes": chosen}
        v.say("  Een chat koppel je daarna met `vor profile link` (komt in de volgende stap).")
    return profiles


def query_secrets(v: Asker, inst: dict, existing: dict[str, str]) -> dict[str, str]:
    if not inst["proactive"]["telegram"]:
        return {}
    v.say("  Maak een bot via @BotFather in Telegram en kopieer het token. Je chat-ID krijg je via @userinfobot.")
    out: dict[str, str] = {}
    for key, query in (("TELEGRAM_BOT_TOKEN", "  Bot-token"), ("TELEGRAM_CHAT_ID", "  Chat-ID")):
        value = v.secret(query, bool(existing.get(key)))
        if value:
            out[key] = value
    return out


def summary(inst: dict) -> list[str]:
    pro = inst["proactive"]
    lines = [
        f"  Naam:        {inst['name']}",
        f"  Taal:        {inst['language']}",
        f"  Tijdzone:    {inst['timezone']}",
        f"  Toon:        {inst['show']} (tegenspraak: {inst['pushback']})",
        f"  Kaders:      {', '.join(inst['scopes'])}",
        *([f"  Profielen:   " + "; ".join(f"{k} ({', '.join(p['scopes'])})" for k, p in inst["profiles"].items())]
          if inst["profiles"] else []),
        f"  Telegram:    {'on' if pro['telegram'] else 'out'}",
    ]
    if pro["telegram"]:
        lines.append(
            f"  Briefing:    {pro['briefing']}, stilte {pro['quiet_hours'][0]}–{pro['quiet_hours'][1]},"
            f" max. {pro['max_messages_per_day']} per dag"
        )
    lines += [
        f"  Brain:       {inst['paths']['brain']}",
        f"  Werkmap:     {inst['paths']['runtime']}",
        f"  Geheimen:    {inst['paths']['env']}",
    ]
    return lines


# ---------------------------------------------------------------- schrijven


def write_secrets(path: Path, new: dict[str, str]) -> None:
    """Voeg geheimen samen met het bestaande bestand; rechten 600. Waarden worden nooit afgedrukt."""
    if not new and path.exists():
        return
    lines: list[str] = []
    seen: set[str] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            if key in new:
                lines.append(f"{key}={new[key]}")
                seen.add(key)
            else:
                lines.append(line)
    else:
        lines.append("# Geheimen van Vör. Rechten 600, nooit in git. Beheerd door `vor setup`.")
    for key, value in new.items():
        if key not in seen:
            lines.append(f"{key}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    old_umask = os.umask(0o077)
    try:
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        os.replace(temporary, path)
    finally:
        os.umask(old_umask)


def create_brain(brain: Path, repo: Path) -> bool:
    """Maak een lege brain uit brain-template, met git. Geeft False als hij al bestond."""
    if (brain / ".vor").is_dir():
        return False
    if brain.exists() and any(brain.iterdir()):
        raise ValueError(f"{brain} bestaat al en is niet leeg; kies een andere map of maak hem leeg")
    shutil.copytree(repo / "brain-template", brain, dirs_exist_ok=True)
    brain.chmod(0o700)
    git = ["git", "-C", str(brain), "-c", "user.name=Vör", "-c", "user.email=vor@localhost"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "vor: lege brain"], check=True)
    return True


def _back_up(path: Path) -> Path:
    target = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, target)
    return target


def finish(v: Asker, inst: dict, config_path: Path, secrets: dict[str, str], repo: Path) -> int:
    settings.save(inst, config_path)
    v.say(f"  ✓ {config_path} opgeslagen")

    env = Path(inst["paths"]["env"])
    if secrets or (inst["proactive"]["telegram"] and not env.exists()):
        try:
            write_secrets(env, secrets)
            v.say(f"  ✓ geheimen opgeslagen in {env} (rechten 600)")
        except PermissionError:
            v.say(f"  ✗ geen schrijfrechten op {env}. Vraag een beheerder:")
            v.say(f"      sudo install -o $USER -m 600 /dev/null {env}  en draai `vor setup` opnieuw")

    brain = Path(inst["paths"]["brain"])
    try:
        if create_brain(brain, repo):
            v.say(f"  ✓ lege brain gemaakt in {brain}")
    except (PermissionError, ValueError, subprocess.CalledProcessError) as e:
        v.say(f"  ✗ brain niet gemaakt: {e}")

    v.say("\nBestanden genereren (vor apply):")
    try:
        res = apply_mod.run_out(apply_mod.create_plan(inst, repo))
        apply_mod.show(res)
    except (ValueError, PermissionError) as e:
        v.say(f"  ✗ {e}")
        return 1

    v.say("\nControle (vor check):")
    code = check_mod.show(check_mod.checks(config_path, repo=repo))

    runtime = inst["paths"]["runtime"]
    v.say("\nVolgende stap:")
    v.say(f"  Eén keer:     cd {runtime} && claude")
    v.say("                log in, vertrouw de map en keur de MCP-server 'vor' goed; daarna /exit")
    v.say("  Diensten:     vor units   (installeert de systemd-units en zet de timers aan)")
    if inst["proactive"]["telegram"]:
        v.say("  Telegram:     sudo systemctl enable --now vor-bridge.service")
    return code


# ---------------------------------------------------------------- hoofdroutines


def interactive(config_path: Path, *, repo: Path | None = None, without_claude: bool = False, v: Asker | None = None) -> int:
    v = v or Asker()
    repo = repo or apply_mod.repo_map()
    try:
        v.say(ABOUT)
        if not without_claude and not step_claude(v):
            if not v.yn("  Toch verdergaan met instellen?", True):
                return 1

        current = settings.supplement({})
        if config_path.exists():
            try:
                current = settings.load(config_path)
                invalid = False
            except settings.InvalidSettings as e:
                invalid = True
                v.say(f"\n{config_path} bevat fouten: {'; '.join(e.errors)}")
            options = ["nalopen en bijwerken", "opnieuw beginnen (met back-up)"]
            if not invalid:
                options.insert(0, "behouden (alleen apply en check)")
            choice = v.choice(f"\nEr is al een installatie ({config_path}). Wat wil je?", options, options[0])
            if choice.startswith("kept"):
                return finish(v, current, config_path, {}, repo)
            if choice.startswith("again"):
                v.say(f"  Back-up: {_back_up(config_path)}")
                current = settings.supplement({})
            elif invalid:
                current = settings.supplement({})

        extended = v.choice(
            "\nHoe wil je instellen?",
            ["snel (naam, taal, Telegram; de rest standaard)", "uitgebreid (alles langslopen)"],
            "snel (naam, taal, Telegram; de rest standaard)",
        ).startswith("extended")
        inst = questions(v, current, extended=extended)
        secrets = query_secrets(v, inst, check_mod.env_reading(Path(inst["paths"]["env"])))

        v.say("\nSamenvatting:")
        for line in summary(inst):
            v.say(line)
        if not v.yn("\nOpslaan en toepassen?", True):
            v.say("Niets opgeslagen.")
            return 1
        return finish(v, inst, config_path, secrets, repo)
    except (Aborted, KeyboardInterrupt):
        v.say("\nAfgebroken; niets opgeslagen.")
        return 130


def not_interactive(
    config_path: Path,
    values: dict,
    *,
    repo: Path | None = None,
    test_claude: bool = False,
    v: Asker | None = None,
) -> int:
    """Voor scripts. Waarden vullen de bestaande vor.yaml (of de standaarden) aan.

    Geheimen komen uit de omgevingsvariabelen TELEGRAM_BOT_TOKEN en TELEGRAM_CHAT_ID.
    """
    v = v or Asker()
    repo = repo or apply_mod.repo_map()
    if test_claude:
        claude = check_mod.claude_path()
        if not claude or not check_mod.test_claude_login(claude)[0]:
            v.say("✗ Claude werkt niet; start `claude` als deze gebruiker en log in.")
            return 1
    basis = settings.load(config_path) if config_path.exists() else settings.supplement({})
    inst = settings._merge(basis, values)
    errors = settings.check(inst)
    if errors:
        for f in errors:
            v.say(f"✗ {f}")
        return 2
    secrets = {k: os.environ[k] for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if os.environ.get(k)}
    return finish(v, inst, config_path, secrets, repo)
