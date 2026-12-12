"""The bridge (ADR 0007): messages from chats to the right Vör profile and the answer back.

This is the core without network. A channel (Telegram) delivers `Message`s and sends the `Answer`s that
`Bridge.process` returns. The rules:

- A chat that is not linked gets no answer (except one line during a link window).
- The profile of a chat determines the workdir, the scopes (`VOR_SCOPES`) and the allowed tools of the session.
- Commands (`/yes`, `/link`, `/stop`, ...) are run by code, never the model, and the deciding ones only for the
  owner in a private chat.
- The answer goes back by code to the chat it came from. The model does not choose the destination.
- The model's session does not get the bridge's secrets (bot token).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

from . import limit
from .linking import OWNER, LinkError, Links

TIMEOUT_SECONDS = 240
MAX_TURNS_PER_SESSION = 40
LIMIT_MESSAGES = 20          # per chat ...
LIMIT_MINUTES = 10            # ... per this many minutes
SYSTEM_TEXT = (
    "Your answer is automatically sent back to the chat the message came from, as plain text. "
    "Use no tools for that. Messages start with a line [channel · name]; that is the sender."
)
NO_PLUGIN = json.dumps({"enabledPlugins": {"telegram@claude-plugins-official": False}})


@dataclass
class Message:
    channel: str
    chat_id: str
    text: str
    sender: str = ""
    chat_type: str = "private"      # "private" or "group"
    label: str = ""               # name of the chat, for the owner on a link request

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
    meta: dict | None = None      # consumption of this turn: turns, tokens, cost (for `vor eval`)


def consumption(data: dict) -> dict:
    """The consumption from the JSON output of `claude -p`: enough to compare two versions."""
    u = data.get("usage") or {}
    return {
        "turns": data.get("num_turns"),
        "input": u.get("input_tokens"),
        "cache_read": u.get("cache_read_input_tokens"),
        "cache_made": u.get("cache_creation_input_tokens"),
        "output": u.get("output_tokens"),
        "cost": data.get("total_cost_usd"),
    }


class Runner(Protocol):
    def execute(self, *, cwd: Path, env: dict[str, str], prompt: str, session: str | None,
                  allowed: list[str]) -> Result: ...


# ---------------------------------------------------------------- starting Claude Code


def build_instruction(claude: str, prompt: str, allowed: list[str], session: str | None) -> list[str]:
    """The command line for one message. The allowed tools are passed explicitly: in a folder that is not yet
    trusted Claude Code ignores the `allow` rules from settings.json."""
    cmd = [claude, "-p", "--output-format", "json", "--append-system-prompt", SYSTEM_TEXT,
           "--settings", NO_PLUGIN]
    if session:
        cmd += ["--resume", session]
    if allowed:
        cmd += ["--allowedTools", *allowed]
    return [*cmd, "--", prompt]


class ClaudeRunner:
    def __init__(self, claude: str | None = None, timeout: int = TIMEOUT_SECONDS):
        self.claude = claude
        self.timeout = timeout

    def execute(self, *, cwd: Path, env: dict[str, str], prompt: str, session: str | None,
                  allowed: list[str]) -> Result:
        claude = self.claude
        if not claude:
            from .check import claude_path

            claude = claude_path()
        if not claude:
            return Result(error="Claude Code not found")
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


# ---------------------------------------------------------------- sessions and state


class Sessions:
    """Per chat the running session. A new day, `/new` or too many turns gives a clean session."""

    def __init__(self, dir_: Path):
        self.path = Path(dir_) / "sessions.json"
        self._state_lock = threading.Lock()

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
        with self._state_lock:
            s = self._read().get(key)
        if s and s.get("day") == day and s.get("turns", 0) < MAX_TURNS_PER_SESSION:
            return s["id"]
        return None

    def store(self, key: str, session: str, day: str) -> None:
        with self._state_lock:
            data = self._read()
            old = data.get(key)
            turns = old["turns"] + 1 if old and old.get("id") == session and old.get("day") == day else 1
            data[key] = {"id": session, "day": day, "turns": turns}
            self._write(data)

    def clear(self, key: str) -> None:
        with self._state_lock:
            data = self._read()
            if data.pop(key, None) is not None:
                self._write(data)


# ---------------------------------------------------------------- the bridge


def _clean(name: str) -> str:
    """A sender name goes into the prompt; no line breaks or brackets with which someone could forge the header."""
    name = re.sub(r"[\x00-\x1f\x7f\[\]·]", " ", name or "")
    return " ".join(name.split())[:40] or "unknown"


class Bridge:
    def __init__(self, inst: dict, links: Links, runner: Runner, *,
                 state: str | Path | None = None, now: Callable[[], datetime] | None = None,
                 base_env: dict[str, str] | None = None, log: Callable[[str], None] | None = None):
        self.inst = inst
        self.k = links
        self.runner = runner
        self.state = Path(state or inst["paths"]["state"])
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.base_env = dict(os.environ if base_env is None else base_env)
        self.log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self.sessions = Sessions(self.state)
        self._lock: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._recent: dict[str, deque] = defaultdict(deque)
        self._warned: set[str] = set()
        self._tz = ZoneInfo(inst["timezone"])

    # ------------------------------------------------------------ helpers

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

    # ------------------------------------------------------------ entry

    def process(self, b: Message) -> list[Answer]:
        """Process one incoming message and return what must be sent."""
        profile = self.k.profile_of(b.channel, b.chat_id)
        if profile is None:
            return self._unknown(b)
        owner = profile == OWNER and b.chat_type == "private"
        text = b.text.strip()
        if text.startswith("/"):
            return self._command(b, profile, owner)
        if self.paused() or not text:
            return []
        if self._too_quick(b.key):
            if b.key in self._warned:
                return []  # one warning per period, no echo of every following message
            self._warned.add(b.key)
            return [self._answer(b.key, "Easy now; try again in a few minutes.")]
        with self._lock[b.key]:  # messages from one chat one after another, not interleaved
            return [self._answer(b.key, self._ask_model(b, profile))]

    # ------------------------------------------------------------ unknown chats

    def _unknown(self, b: Message) -> list[Answer]:
        try:
            a = self.k.register_chat(b.channel, b.chat_id, b.label or b.sender or b.key)
        except LinkError as e:
            self.log(f"linking: {e}")
            return []
        if a["status"] != "wait" or not a.get("new"):
            return []
        notification = (f"New chat '{a['label']}' asks for access as '{a['profile']}'. Approve? Send /yes {a['code']} "
                   "or /no. In a group everyone in it can use Vör with this profile.")
        out = [self._answer(s, notification) for s in self._owner_chats()]
        out.append(self._answer(b.key, "I have passed on your request. Please wait until the owner approves."))
        return out

    # ------------------------------------------------------------ commands (code, not the model)

    def _command(self, b: Message, profile: str, owner: bool) -> list[Answer]:
        words = b.text.strip().split()
        cmd = words[0].lower().split("@")[0]
        arg = words[1] if len(words) > 1 else ""
        s = b.key
        if cmd == "/start":
            return [] if self.paused() else [self._answer(s, "Hi! Feel free to send me a message.")]
        if self.paused() and not (owner and cmd == "/resume"):
            return []
        if cmd == "/new":
            self.sessions.clear(s)
            return [self._answer(s, "Fine, we start with a clean slate.")]
        if not owner:
            return [self._answer(s, "I do not know that command.")]
        try:
            if cmd == "/stop":
                self.state.mkdir(parents=True, exist_ok=True)
                self._pause.touch()
                return [self._answer(s, "Paused. I do nothing until you send /resume.")]
            if cmd == "/resume":
                self._pause.unlink(missing_ok=True)
                return [self._answer(s, "I am back.")]
            if cmd == "/link":
                v = self.k.open_window(arg)
                return [self._answer(s, f"Link window for '{arg}' is open until {v['until'][11:16]} (UTC). "
                                          "Have the new chat send the bot a message now; I will then ask you for approval.")]
            if cmd == "/yes":
                r = self.k.approve(arg)
                return [self._answer(s, f"Linked: {r['label']} → {r['profile']}."),
                        self._answer(r["key"], "You are linked. What can I help with?")]
            if cmd == "/no":
                r = self.k.reject()
                return [self._answer(s, "Refused." if r["key"] else "Nobody was waiting.")]
            if cmd in ("/agents", "/agent-view", "/agent-approve", "/agent-archive"):
                from . import specialists

                try:
                    if cmd == "/agents":
                        lines = [f"{kind}: {n}" for kind in ("drafts", "active") for n in specialists.items(self.inst, kind)]
                        return [self._answer(s, "\n".join(lines) or "There are no own specialists.")]
                    if not arg:
                        return [self._answer(s, f"Say which: {cmd} <name>.")]
                    if cmd == "/agent-view":
                        return [self._answer(s, specialists.view(self.inst, arg))]
                    if cmd == "/agent-approve":
                        specialists.approve(self.inst, arg)
                        return [self._answer(s, f"{arg} is active. It works in new conversations.")]
                    specialists.archive(self.inst, arg)
                    return [self._answer(s, f"{arg} is in the archive.")]
                except specialists.SpecialistError as e:
                    return [self._answer(s, f"That did not work: {e}")]
            if cmd == "/card":
                from . import card

                if arg in ("erase", "clear"):
                    return [self._answer(s, "The profile card is erased." if card.clear(self.inst["paths"]["brain"]) else "There was no card.")]
                text, _ = card.read(self.inst["paths"]["brain"])
                return [self._answer(s, text or "There is no profile card yet.")]
            if cmd in ("/skills", "/view", "/approve", "/archive", "/undo"):
                return [self._answer(s, self._skill_command(cmd, arg))]
        except LinkError as e:
            return [self._answer(s, f"That did not work: {e}")]
        return [self._answer(s, "I do not know that command.")]

    def _skill_command(self, cmd: str, name: str) -> str:
        """The owner decides on self-made skills; the model cannot do this (deny), only this code."""
        from . import skills

        try:
            if cmd == "/skills":
                lines = [f"{kind}: {s['name']}" + (f" (trial until {s['trial_until'][:10]})" if s.get("trial_until") else "")
                          for kind in ("active", "drafts") for s in skills.items(self.inst, kind)]
                return "\n".join(lines) or "There are no self-made skills yet."
            if cmd == "/undo":
                before = {x["name"]: x.get("evidence", []) for x in skills.items(self.inst)}
                r = skills.revert(self.inst)
                if not r:
                    return "There is nothing to revert."
                for name, evidence in before.items():
                    if name not in {x["name"] for x in skills.items(self.inst)}:
                        skills.remember_refused(self.inst, name, evidence, "reverted by the owner")
                return f"Reverted: {r}"
            if not name:
                return f"Say which skill: {cmd} <name>. With /skills you see them."
            if cmd == "/view":
                return skills.view(self.inst, name)
            if cmd == "/approve":
                skills.approve(self.inst, name)
                return f"{name} is approved and active."
            skills.archive(self.inst, name, "by the owner via Telegram", by="user")
            return f"{name} is in the archive."
        except skills.SkillError as e:
            return f"That did not work: {e}"

    # ------------------------------------------------------------ the model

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
            raise LinkError(f"the workdir of '{profile}' is not ready ({settings}); run `vor apply`") from e
        # Clean: the model never gets the bridge's secrets (bot token, etc.).
        env = {k: v for k, v in self.base_env.items() if not k.startswith("TELEGRAM_") and k not in ("VOR_SCOPES", "VOR_PROFILE")}
        env["VOR_BRAIN"] = paths["brain"]
        env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
        env.update(limit.plugin_env(paths["runtime"]))   # the subscription limit meter
        if scopes is not None:
            env["VOR_SCOPES"] = ",".join(scopes)
            env["VOR_PROFILE"] = profile
        return cwd, env, allowed

    def _prompt(self, b: Message) -> str:
        kind = "group" if b.chat_type == "group" else "private"
        context = ""
        if kind == "private" and b.key in self._owner_chats():
            from . import proactive

            context = proactive.context_for_answer(self.state, self.now())
        return f"{context}[{b.channel} · {_clean(b.sender)} · {kind}]\n{b.text.strip()}"

    def _ask_model(self, b: Message, profile: str) -> str:
        try:
            cwd, env, allowed = self._environment(profile)
        except LinkError as e:
            self.log(f"bridge: {e}")
            return "Something is wrong with my installation; the owner needs to take a look."
        day = self._day()
        session = self.sessions.active(b.key, day)
        prompt = self._prompt(b)
        start = self.now()
        res = self.runner.execute(cwd=cwd, env=env, prompt=prompt, session=session, allowed=allowed)
        if res.error and session:  # the running session no longer exists: once more clean
            self.sessions.clear(b.key)
            res = self.runner.execute(cwd=cwd, env=env, prompt=prompt, session=None, allowed=allowed)
        duration = (self.now() - start).total_seconds()
        self.log(f"bridge: {b.key} profile={profile} session={'yes' if session else 'no'} "
                 f"{'error: ' + res.error if res.error else 'ok'} {duration:.1f}s")
        if res.error:
            return "That did not work for a moment. Try again shortly."
        if res.session:
            self.sessions.store(b.key, res.session, day)
        return res.text or "I have no answer to that."
