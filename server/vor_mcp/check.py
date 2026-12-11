"""`vor check`: check the installation. Per problem one line of explanation and the fix."""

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

OK, ERROR, WARNING, SKIPPED = "ok", "error", "warning", "skipped"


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
    """Ask a real, short test question on the cheapest model."""
    try:
        r = subprocess.run(
            [claude, "-p", "--model", "haiku", "Answer with exactly the word: ok"],
            capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    text = (r.stdout or "").strip()
    if r.returncode == 0 and "ok" in text.lower():
        return True, text
    return False, (r.stderr or text or f"exit code {r.returncode}").strip().splitlines()[-1][:200]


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
        out.append(Check("vor.yaml", ERROR, f"{config_path} is missing", "run `vor setup`"))
        return out
    except settings.InvalidSettings as e:
        for f in e.errors:
            out.append(Check("vor.yaml", ERROR, f, f"adjust {config_path} or run `vor setup`"))
        return out

    paths = inst["paths"]

    # 2. runtime up to date
    try:
        res = apply_mod.run_out(apply_mod.create_plan(inst, repo), dry=True)
        if res.changes:
            out.append(Check("runtime", ERROR, f"{res.changes} file(s) are behind vor.yaml",
                                "run `vor apply`"))
        else:
            out.append(Check("runtime", OK, paths["runtime"]))
    except TemplateError as e:
        out.append(Check("runtime", ERROR, f"template in the repo is not right: {e}", "update the repo (git pull)"))
    except ValueError as e:
        out.append(Check("runtime", ERROR, str(e), "adjust paths.runtime in vor.yaml"))

    # 3. brain
    brain = Path(paths["brain"])
    if not (brain / ".vor").is_dir():
        out.append(Check("brain", ERROR, f"{brain} is not a vor-brain", "run `vor setup` (creates the brain)"))
    else:
        mode = stat.S_IMODE(brain.stat().st_mode)
        if mode & 0o077:
            out.append(Check("brain", ERROR, f"{brain} is readable by others ({oct(mode)})", f"chmod 700 {brain}"))
        elif not (brain / ".git").exists():
            out.append(Check("brain", ERROR, f"{brain} is not a git repo", f"git -C {brain} init"))
        else:
            out.append(Check("brain", OK, str(brain)))

    # 4. Claude Code
    claude = claude_path()
    if not claude:
        out.append(Check("claude", ERROR, "Claude Code not found",
                            "npm install --prefix ~/.local -g @anthropic-ai/claude-code"))
    elif deep:
        succeeded, notification = test_claude_login(claude)
        if succeeded:
            out.append(Check("claude-login", OK, "test question answered"))
        else:
            out.append(Check("claude-login", ERROR, f"test question failed: {notification}", "start `claude` as this user and log in with your subscription"))
    else:
        out.append(Check("claude", OK, f"{claude} (login not tested; use --deep)"))

    # 5. secrets
    env = Path(paths["env"])
    if not env.exists():
        status = ERROR if inst["proactive"]["telegram"] else SKIPPED
        out.append(Check("secrets", status, f"{env} is missing", "run `vor setup`" if status == ERROR else ""))
    else:
        mode = stat.S_IMODE(env.stat().st_mode)
        if mode & 0o077:
            out.append(Check("secrets", ERROR, f"{env} is readable by others ({oct(mode)})", f"chmod 600 {env}"))
        else:
            out.append(Check("secrets", OK, str(env)))
        if inst["proactive"]["telegram"]:
            try:
                values = _env_reading(env)
            except PermissionError:
                values = None
            if values is None:
                out.append(Check("telegram", WARNING, f"{env} not readable by this user"))
            elif not (values.get("TELEGRAM_BOT_TOKEN") and values.get("TELEGRAM_CHAT_ID")):
                out.append(Check("telegram", ERROR, "bot token or chat ID is missing", "run `vor setup`"))
            else:
                out.append(Check("telegram", OK, "token and chat ID present"))

    # 5a. links chat → profile
    out.extend(_link_checks(inst))

    # 5b. timezone and timer
    out.extend(_timezone_checks(inst, repo))

    # 5c. subscription limits (the vor-meter mod)
    out.extend(_limit_checks(inst))

    # 6. services
    if shutil.which("systemctl") and Path("/run/systemd/system").exists():
        def active(unit: str) -> bool:
            return subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() == "active"

        if active("vor-agent.service"):   # the old plugin agent from before the bridge (ADR 0007)
            out.append(Check("telegram", ERROR, "the old vor-agent is still running and reads the same bot as the bridge",
                                "sudo systemctl disable --now vor-agent.service"))
        expected = ["vor-sleep-phase.timer", "vor-watch.timer", "vor-task-run.timer"]
        if inst["proactive"]["telegram"]:
            expected = ["vor-bridge.service", *expected, "vor-briefing.timer", "vor-evening-question.timer"]
        for unit in expected:
            r = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
            if r.stdout.strip() == "active":
                out.append(Check(unit, OK))
            else:
                out.append(Check(unit, WARNING, f"not active ({r.stdout.strip() or 'unknown'})",
                                    f"vor units && sudo systemctl enable --now {unit}"))
    else:
        out.append(Check("services", SKIPPED, "no systemd on this system"))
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
                            f"chats belong to profile(s) that are no longer in vor.yaml: {', '.join(unknown)}",
                            "vor profile unlink <profile>"))
    if inst["proactive"]["telegram"]:
        if not per_profile.get(OWNER):
            out.append(Check("links", WARNING, "your own chat is not yet linked to `me`",
                                "vor profile link-direct me telegram:<your-chat-id>"))
        else:
            text = ", ".join(f"{p}: {n}" for p, n in sorted(per_profile.items()))
            out.append(Check("links", OK, text))
    if data["waiting"]:
        out.append(Check("linking", WARNING,
                            f"a chat is waiting for approval for '{data['waiting']['profile']}'",
                            f"vor profile approve {data['waiting']['code']}  (or: vor profile reject)"))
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
        return [Check("limit", SKIPPED, "no measurement yet (comes after the first Claude session with the meter)")]
    text = limit.summary(measurement)
    if limit.is_old(measurement):
        return [Check("limit", SKIPPED, f"{text} (measurement is older than 90 minutes)")]
    if limit.highest(measurement) >= 80:
        return [Check("limit", WARNING, text, "background work (sleep phase, learning) preferably waits until the window resets")]
    return [Check("limit", OK, text)]


def _timezone_checks(inst: dict, repo: Path | None) -> list[Check]:
    out: list[Check] = []
    tz = inst["timezone"]
    system = _system_timezone()
    if system and system != tz:
        out.append(Check("timezone", WARNING,
                            f"vor.yaml says {tz}, this machine is on {system} (log and notifications)",
                            f"sudo timedatectl set-timezone {tz}"))
    elif system:
        out.append(Check("timezone", OK, tz))
    installed = SYSTEMD_MAP / "vor-sleep-phase.timer"
    made = Path(inst["paths"]["runtime"]) / "systemd" / "vor-sleep-phase.timer"
    if installed.exists() and made.exists() and installed.read_text() != made.read_text():
        out.append(Check("sleep-phase-timer", WARNING, "the installed timer differs from vor.yaml",
                            f"sudo cp {made} {installed} && sudo systemctl daemon-reload && "
                            "sudo systemctl restart vor-sleep-phase.timer"))
    return out


def show(items: list[Check], out=None) -> int:
    out = out or sys.stdout
    """Print the checks; return 1 if there is an error."""
    chars = {OK: "✓", ERROR: "✗", WARNING: "!", SKIPPED: "-"}
    for c in items:
        line = f"  {chars[c.status]} {c.name}"
        if c.explanation:
            line += f": {c.explanation}"
        print(line, file=out)
        if c.solution and c.status in (ERROR, WARNING):
            print(f"      → {c.solution}", file=out)
    errors = sum(c.status == ERROR for c in items)
    print("All good." if not errors else f"{errors} problem(s) found.", file=out)
    return 1 if errors else 0


def env_reading(path: Path) -> dict[str, str]:
    return _env_reading(path) if path.exists() else {}

