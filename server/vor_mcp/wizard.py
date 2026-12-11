"""`vor setup`: the wizard. First Claude, then the settings, then apply and check.

Principles (PRD §8): first test whether Claude works; quick or extended; an existing installation is
kept, reviewed or (with a backup) set up again, never silently erased; secrets are entered
invisibly; `--non-interactive` for scripts.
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
  Vör  /vœːr/  ("vur", like the French "veur")
  n. f. — Old Norse Vǫr, "the careful one"

  1. In Norse mythology: goddess of wisdom. According to the
     Prose Edda so wise and inquisitive that nothing stays
     hidden from her.
  2. A personal assistant with its own memory, which
     remembers what you tell it, makes connections and gets
     a little wiser every night.

  Also written: Vor (file names, hostname).
"""


class Aborted(Exception):
    pass


class Asker:
    """All interaction in one place, so the wizard can be tested."""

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
            self.say("  This field is required.")

    def yn(self, query: str, default: bool) -> bool:
        while True:
            answer = self._read(f"{query} [{'Y/n' if default else 'y/N'}]: ").lower()
            if not answer:
                return default
            if answer in ("y", "yes", "j", "ja"):
                return True
            if answer in ("n", "no", "nee"):
                return False
            self.say("  Answer with y or n.")

    def choice(self, query: str, options: list[str], default: str) -> str:
        self.say(query)
        for i, option in enumerate(options, 1):
            self.say(f"  {i}. {option}{'  (current)' if option == default else ''}")
        while True:
            answer = self._read(f"Choice [{options.index(default) + 1 if default in options else 1}]: ")
            if not answer:
                return default if default in options else options[0]
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return options[int(answer) - 1]
            self.say(f"  Kies 1 t/m {len(options)}.")

    def secret(self, query: str, present: bool) -> str | None:
        """Invisible input. Empty = keep the existing value (None)."""
        hint = " (leave empty = keep current)" if present else ""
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
            self.say("  Use HH:MM, for example 07:00.")


# ---------------------------------------------------------------- Claude


def step_claude(v: Asker) -> bool:
    """Check whether Claude Code works with the subscription. Returns True if it works."""
    v.say("\n1. Claude")
    claude = check_mod.claude_path()
    if not claude:
        v.say("  Claude Code was not found. Install it as this user:")
        v.say("    npm install --prefix ~/.local -g @anthropic-ai/claude-code")
        return False
    v.say("  Sending a test question (can take half a minute)…")
    succeeded, notification = check_mod.test_claude_login(claude)
    if succeeded:
        v.say("  ✓ Claude works.")
        return True
    v.say(f"  ✗ Claude does not answer: {notification}")
    if v.yn("  Log in with your subscription now? (Claude starts; log in and quit with /exit)", True):
        subprocess.run([claude])
        succeeded, notification = check_mod.test_claude_login(claude)
        v.say("  ✓ Claude works." if succeeded else f"  ✗ Still not: {notification}")
    return succeeded


# ---------------------------------------------------------------- questions


def questions(v: Asker, current: dict, *, extended: bool) -> dict:
    inst = copy.deepcopy(current)
    v.say("\n2. About you")
    inst["name"] = v.text("  What may Vör call you?", current["name"], required=True)
    inst["language"] = v.text("  In which language does Vör talk to you?", current["language"], required=True)
    while True:
        inst["timezone"] = v.text("  Timezone (for the sleep phase and notifications)", current["timezone"], required=True)
        if not any(f.startswith("timezone") for f in settings.check(inst)):
            break
        v.say("  I do not know that timezone; try e.g. Europe/Amsterdam.")

    if extended:
        inst["units"] = v.text("  Units and notation", current["units"], required=True)
        inst["about_user"] = v.text(
            "  One sentence about yourself, so Vör picks the right level (optional)", current["about_user"]
        )
        v.say("\n3. Personality")
        inst["tone"] = v.choice("  Tone:", settings.TONE_OPTIONS, current["tone"])
        inst["pushback"] = v.choice(
            "  When may Vör push back on you?", settings.PUSHBACK_OPTIONS, current["pushback"]
        )
        w = current["workflow"]
        inst["workflow"] = {
            "step_by_step": v.yn("  Explanations step by step (one step, then wait for \"done\")?", w["step_by_step"]),
            "honest_about_uncertainty": v.yn("  Say honestly when it is not sure about something?", w["honest_about_uncertainty"]),
            "make_connections": v.yn("  Make connections with earlier conversations on its own?", w["make_connections"]),
            "evening_layout": v.yn("  Split big things into pieces of one evening?", w["evening_layout"]),
        }
        v.say("\n4. Memory")
        while True:
            text = v.text("  Scopes (subject areas), separated by commas", ", ".join(current["scopes"]))
            scopes = [k.strip().lower().replace(" ", "_") for k in text.split(",") if k.strip()]
            error = [k for k in scopes if not re.match(r"^[a-z][a-z0-9_]{0,39}$", k)]
            if scopes and not error:
                inst["scopes"] = scopes
                break
            v.say("  Use short names with letters, digits and _, for example: family, homelab")
        inst["profiles"] = query_profiles(v, inst)

    v.say("\n5. Telegram" if extended else "\n3. Telegram")
    pro = copy.deepcopy(current["proactive"])
    pro["telegram"] = v.yn("  Do you want Vör to send messages via Telegram?", pro["telegram"])
    if extended and pro["telegram"]:
        pro["briefing"] = v.time("  Time of the morning briefing", pro["briefing"])
        pro["quiet_hours"] = [v.time("  Quiet from", pro["quiet_hours"][0]), v.time("  Quiet until", pro["quiet_hours"][1])]
        while True:
            m = v.text("  Maximum number of messages per day", str(pro["max_messages_per_day"]))
            if m.isdigit() and 0 <= int(m) <= 20:
                pro["max_messages_per_day"] = int(m)
                break
            v.say("  Kies 0 t/m 20.")
    inst["proactive"] = pro

    if extended:
        v.say("\n6. Paths")
        for key, query in (("brain", "Memory (brain)"), ("runtime", "Vör's workdir"), ("env", "Secrets")):
            while True:
                path = v.text(f"  {query}", current["paths"][key])
                if path.startswith("/"):
                    inst["paths"][key] = path
                    break
                v.say("  Use an absolute path.")
    return inst


def query_profiles(v: Asker, inst: dict) -> dict:
    """Extra profiles besides yourself, for example for the family. Each sees only the scopes you choose."""
    profiles = copy.deepcopy(inst.get("profiles") or {})
    if profiles:
        v.say("  Existing profiles: " + ", ".join(f"{k} ({', '.join(p['scopes'])})" for k, p in profiles.items()))
    while v.yn("  Do you want to add an extra profile (for example for the family)? It sees only the scopes you choose",
               False):
        while True:
            key = v.text("  Short name of the profile (e.g. family)", "").strip().lower()
            if not re.match(r"^[a-z][a-z0-9_]{0,29}$", key) or key == "me":
                v.say("  Use a short name with lowercase letters, digits and _ (not 'me').")
            elif key in profiles:
                v.say("  That name already exists.")
            else:
                break
        name = v.text("  How does Vör address this profile?", key.capitalize(), required=True)
        while True:
            text = v.text(f"  Which scopes may this profile see? Choose from: {', '.join(inst['scopes'])}", "")
            chosen = [k.strip() for k in text.split(",") if k.strip()]
            if chosen and all(k in inst["scopes"] for k in chosen):
                break
            v.say("  Choose at least one scope from the list.")
        profiles[key] = {"name": name, "scopes": chosen}
        v.say("  You link a chat afterwards with `vor profile link` (comes in the next step).")
    return profiles


def query_secrets(v: Asker, inst: dict, existing: dict[str, str]) -> dict[str, str]:
    if not inst["proactive"]["telegram"]:
        return {}
    v.say("  Make a bot via @BotFather in Telegram and copy the token. You get your chat ID via @userinfobot.")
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
        f"  Timezone:    {inst['timezone']}",
        f"  Tone:        {inst["tone"]} (pushback: {inst['pushback']})",
        f"  Scopes:      {', '.join(inst['scopes'])}",
        *([f"  Profiles:    " + "; ".join(f"{k} ({', '.join(p['scopes'])})" for k, p in inst["profiles"].items())]
          if inst["profiles"] else []),
        f"  Telegram:    {'on' if pro['telegram'] else 'out'}",
    ]
    if pro["telegram"]:
        lines.append(
            f"  Briefing:    {pro['briefing']}, quiet {pro['quiet_hours'][0]}–{pro['quiet_hours'][1]},"
            f" max. {pro['max_messages_per_day']} per day"
        )
    lines += [
        f"  Brain:       {inst['paths']['brain']}",
        f"  Workdir:     {inst['paths']['runtime']}",
        f"  Secrets:     {inst['paths']['env']}",
    ]
    return lines


# ---------------------------------------------------------------- writing


def write_secrets(path: Path, new: dict[str, str]) -> None:
    """Merge secrets with the existing file; permissions 600. Values are never printed."""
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
        lines.append("# Vör's secrets. Permissions 600, never in git. Managed by `vor setup`.")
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
    """Make an empty brain from brain-template, with git. Returns False if it already existed."""
    if (brain / ".vor").is_dir():
        return False
    if brain.exists() and any(brain.iterdir()):
        raise ValueError(f"{brain} already exists and is not empty; choose another folder or empty it")
    shutil.copytree(repo / "brain-template", brain, dirs_exist_ok=True)
    brain.chmod(0o700)
    git = ["git", "-C", str(brain), "-c", "user.name=Vör", "-c", "user.email=vor@localhost"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "vor: empty brain"], check=True)
    return True


def _back_up(path: Path) -> Path:
    target = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, target)
    return target


def finish(v: Asker, inst: dict, config_path: Path, secrets: dict[str, str], repo: Path) -> int:
    settings.save(inst, config_path)
    v.say(f"  ✓ {config_path} saved")

    env = Path(inst["paths"]["env"])
    if secrets or (inst["proactive"]["telegram"] and not env.exists()):
        try:
            write_secrets(env, secrets)
            v.say(f"  ✓ secrets saved in {env} (permissions 600)")
        except PermissionError:
            v.say(f"  ✗ no write permission on {env}. Ask an administrator:")
            v.say(f"      sudo install -o $USER -m 600 /dev/null {env}  and run `vor setup` again")

    brain = Path(inst["paths"]["brain"])
    try:
        if create_brain(brain, repo):
            v.say(f"  ✓ empty brain made in {brain}")
    except (PermissionError, ValueError, subprocess.CalledProcessError) as e:
        v.say(f"  ✗ brain not made: {e}")

    v.say("\nGenerating files (vor apply):")
    try:
        res = apply_mod.run_out(apply_mod.create_plan(inst, repo))
        apply_mod.show(res)
    except (ValueError, PermissionError) as e:
        v.say(f"  ✗ {e}")
        return 1

    v.say("\nCheck (vor check):")
    code = check_mod.show(check_mod.checks(config_path, repo=repo))

    runtime = inst["paths"]["runtime"]
    v.say("\nNext step:")
    v.say(f"  Once:         cd {runtime} && claude")
    v.say("                log in, trust the folder and approve the MCP server 'vor'; then /exit")
    v.say("  Services:     vor units   (installs the systemd units and enables the timers)")
    if inst["proactive"]["telegram"]:
        v.say("  Telegram:     sudo systemctl enable --now vor-bridge.service")
    return code


# ---------------------------------------------------------------- main routines


def interactive(config_path: Path, *, repo: Path | None = None, without_claude: bool = False, v: Asker | None = None) -> int:
    v = v or Asker()
    repo = repo or apply_mod.repo_map()
    try:
        v.say(ABOUT)
        if not without_claude and not step_claude(v):
            if not v.yn("  Continue with setup anyway?", True):
                return 1

        current = settings.supplement({})
        if config_path.exists():
            try:
                current = settings.load(config_path)
                invalid = False
            except settings.InvalidSettings as e:
                invalid = True
                v.say(f"\n{config_path} contains errors: {'; '.join(e.errors)}")
            options = ["review and update", "start over (with backup)"]
            if not invalid:
                options.insert(0, "keep (only apply and check)")
            choice = v.choice(f"\nThere is already an installation ({config_path}). What do you want?", options, options[0])
            if choice.startswith("keep"):
                return finish(v, current, config_path, {}, repo)
            if choice.startswith("start over"):
                v.say(f"  Back-up: {_back_up(config_path)}")
                current = settings.supplement({})
            elif invalid:
                current = settings.supplement({})

        extended = v.choice(
            "\nHow do you want to set up?",
            ["quick (name, language, Telegram; the rest default)", "extended (go through everything)"],
            "quick (name, language, Telegram; the rest default)",
        ).startswith("extended")
        inst = questions(v, current, extended=extended)
        secrets = query_secrets(v, inst, check_mod.env_reading(Path(inst["paths"]["env"])))

        v.say("\nSummary:")
        for line in summary(inst):
            v.say(line)
        if not v.yn("\nSave and apply?", True):
            v.say("Nothing saved.")
            return 1
        return finish(v, inst, config_path, secrets, repo)
    except (Aborted, KeyboardInterrupt):
        v.say("\nAborted; nothing saved.")
        return 130


def not_interactive(
    config_path: Path,
    values: dict,
    *,
    repo: Path | None = None,
    test_claude: bool = False,
    v: Asker | None = None,
) -> int:
    """For scripts. Values complete the existing vor.yaml (or the defaults).

    Secrets come from the environment variables TELEGRAM_BOT_TOKEN en TELEGRAM_CHAT_ID.
    """
    v = v or Asker()
    repo = repo or apply_mod.repo_map()
    if test_claude:
        claude = check_mod.claude_path()
        if not claude or not check_mod.test_claude_login(claude)[0]:
            v.say("✗ Claude does not work; start `claude` as this user and log in.")
            return 1
    base = settings.load(config_path) if config_path.exists() else settings.supplement({})
    inst = settings._merge(base, values)
    errors = settings.check(inst)
    if errors:
        for f in errors:
            v.say(f"✗ {f}")
        return 2
    secrets = {k: os.environ[k] for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if os.environ.get(k)}
    return finish(v, inst, config_path, secrets, repo)
