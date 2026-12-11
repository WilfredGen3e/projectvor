"""Links between chats and profiles (ADR 0007).

A link is `channel:id` → profile, for example `telegram:123` → `family`. They are not in `vor.yaml`
but in `links.json` in the state folder (permissions 600), and are only made with the owner's approval:

1. The owner opens a link window for a profile (command line or own chat): ten minutes.
2. The first unknown chat that writes in that time becomes "waiting", with a code.
3. The owner approves that code (or refuses). Only then is the chat linked.

Unknown chats never get an answer outside a link window. Everything here is plain code; the model
decides nothing and so cannot give itself or anyone else access.
"""

from __future__ import annotations

import fcntl
import hmac
import json
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWNER = "me"
WINDOW_MINUTES = 10
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,19}:-?[A-Za-z0-9_.@-]{1,64}$")
_CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O and 1/I


class LinkError(ValueError):
    """Something the owner can read and resolve."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _time(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _key(channel: str, id_: str | int) -> str:
    key = f"{channel}:{id_}"
    if not _KEY.match(key):
        raise LinkError(f"'{key}' is not a valid chat (expected for example telegram:123)")
    return key


class Links:
    """The links on disk. Every operation takes a lock, so the bridge and the command line do not
    overwrite each other."""

    def __init__(self, state_dir: str | Path, profiles: set[str] | list[str], *, now=_now):
        self.map = Path(state_dir)
        self.path = self.map / "links.json"
        self.profiles = set(profiles) | {OWNER}
        self.now = now

    # ------------------------------------------------------------ storage

    @contextmanager
    def _slot(self):
        self.map.mkdir(parents=True, exist_ok=True)
        with open(self.map / "links.lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except ValueError as e:
            raise LinkError(f"{self.path} is damaged: {e}") from e
        data.setdefault("links", {})
        data.setdefault("window", None)
        data.setdefault("waiting", None)
        return data

    def _write(self, data: dict) -> None:
        temporary = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(temporary, self.path)
        os.chmod(self.path, 0o600)

    def _check_profile(self, profile: str) -> None:
        if profile not in self.profiles:
            raise LinkError(f"profile '{profile}' does not exist in vor.yaml; choose from {', '.join(sorted(self.profiles))}")

    def _expired(self, data: dict) -> bool:
        """Clean up an expired window (and what was waiting in it). Returns True if something changed."""
        v = data["window"]
        if v and datetime.fromisoformat(v["until"]) <= self.now():
            data["window"] = data["waiting"] = None
            return True
        return False

    # ------------------------------------------------------------ lookup

    def profile_of(self, channel: str, id_: str | int) -> str | None:
        """The profile of a chat, or None if it is not linked (then it gets no answer)."""
        with self._slot():
            data = self._read()
        k = data["links"].get(_key(channel, id_))
        return k["profile"] if k and k["profile"] in self.profiles else None

    def chats_of(self, profile: str) -> list[str]:
        with self._slot():
            data = self._read()
        return [s for s, k in data["links"].items() if k["profile"] == profile]

    def snapshot(self) -> dict:
        """Read only, without a lock or creating folders (for `vor check`)."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            data = {}
        return {"links": data.get("links", {}), "window": data.get("window"),
                "waiting": data.get("waiting")}

    def overview(self) -> dict:
        with self._slot():
            data = self._read()
            if self._expired(data):
                self._write(data)
        return data

    # ------------------------------------------------------------ linking with approval

    def open_window(self, profile: str, *, minutes: int = WINDOW_MINUTES) -> dict:
        """Only the owner calls this (command line or own chat); the caller checks that."""
        self._check_profile(profile)
        if profile == OWNER:
            raise LinkError("an extra chat for yourself you link with `link-direct`; the link window is for other profiles")
        with self._slot():
            data = self._read()
            self._expired(data)
            data["window"] = {"profile": profile, "until": _time(self.now() + timedelta(minutes=minutes))}
            data["waiting"] = None
            self._write(data)
            return dict(data["window"])

    def registration(self, channel: str, id_: str | int, label: str) -> dict:
        """An unknown chat wrote to the bot. Returns {"status": "unknown"} (do not answer) or
        {"status": "wait", "code", "profile", "label"} (ask the owner for approval)."""
        key = _key(channel, id_)
        with self._slot():
            data = self._read()
            if self._expired(data):
                self._write(data)
            if key in data["links"]:
                return {"status": "linked", "profile": data["links"][key]["profile"]}
            if not data["window"]:
                return {"status": "unknown"}
            w = data["waiting"]
            if w and w["key"] == key:
                return {"status": "wait", **w, "new": False}
            if w:
                return {"status": "unknown"}  # a chat is already waiting for approval; others are ignored
            code = "".join(secrets.choice(_CODE_CHARS) for _ in range(6))
            w = {"key": key, "label": label[:80], "code": code, "profile": data["window"]["profile"],
                 "since": _time(self.now())}
            data["waiting"] = w
            self._write(data)
            return {"status": "wait", **w, "new": True}

    def agreement(self, code: str) -> dict:
        """The owner approves the waiting chat. Closes the link window."""
        with self._slot():
            data = self._read()
            self._expired(data)
            w = data["waiting"]
            if not w:
                raise LinkError("no chat is waiting for approval (the link window is closed or expired)")
            if not hmac.compare_digest(w["code"], (code or "").strip().upper()):
                raise LinkError("that code is not correct")
            data["links"][w["key"]] = {"profile": w["profile"], "label": w["label"],
                                                 "linked": _time(self.now())}
            data["window"] = data["waiting"] = None
            self._write(data)
            return {"status": "linked", "key": w["key"], "profile": w["profile"], "label": w["label"]}

    def reject(self) -> dict:
        """The owner refuses the waiting chat. The link window closes too."""
        with self._slot():
            data = self._read()
            w = data["waiting"]
            data["window"] = data["waiting"] = None
            self._write(data)
            return {"status": "rejected", "key": w["key"] if w else None}

    # ------------------------------------------------------------ direct and unlinking

    def link_direct(self, profile: str, channel: str, id_: str | int, label: str = "") -> dict:
        """Without a link window: for the owner's first chat and for whoever sits on the LXC itself."""
        self._check_profile(profile)
        key = _key(channel, id_)
        with self._slot():
            data = self._read()
            data["links"][key] = {"profile": profile, "label": label[:80], "linked": _time(self.now())}
            self._write(data)
        return {"status": "linked", "key": key, "profile": profile}

    def ensure_owner(self, channel: str, id_: str | int) -> bool:
        """The chat from `vor.env` belongs to the owner as long as `me` has no chats yet. True if linked."""
        key = _key(channel, id_)
        with self._slot():
            data = self._read()
            if any(k["profile"] == OWNER for k in data["links"].values()) or key in data["links"]:
                return False
            data["links"][key] = {"profile": OWNER, "label": "owner", "linked": _time(self.now())}
            self._write(data)
            return True

    def unlinking(self, what: str) -> list[str]:
        """A chat (`telegram:123`) or all chats of a profile. The owner's last chat stays."""
        with self._slot():
            data = self._read()
            choose = [s for s, k in data["links"].items() if s == what or k["profile"] == what]
            if not choose:
                raise LinkError(f"nothing found to unlink for '{what}'")
            rest = [s for s, k in data["links"].items() if k["profile"] == OWNER and s not in choose]
            if not rest and any(data["links"][s]["profile"] == OWNER for s in choose):
                raise LinkError("you cannot unlink your last own chat; you would lock yourself out")
            for s in choose:
                del data["links"][s]
            self._write(data)
            return choose
