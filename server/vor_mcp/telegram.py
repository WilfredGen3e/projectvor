"""Telegram for the bridge (ADR 0007): fetch and send messages with only the standard library.

`TelegramApi` talks to the Bot API. `to_message` turns an update into a `Message` (or nothing). `TelegramBridge`
fetches updates with long polling (outbound, no open port), lets the `Bridge` process them and sends the
answers back. Typing indicator and reaction only go to chats that are already linked, so an unknown chat
cannot see that anything is listening.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .bridge import Answer, Message, Bridge

MAX_CHAR = 4000            # Telegram refuses more than 4096 per message
OLD_AFTER_SECONDEN = 15 * 60   # messages from before a standstill are no longer answered
TYPES_EVERY = 4.0
REACTION = "👀"


class TelegramError(Exception):
    def __init__(self, code: int, description: str, retry_after: int | None = None):
        super().__init__(f"Telegram {code}: {description}")
        self.code, self.description, self.retry_after = code, description, retry_after


class TelegramApi:
    def __init__(self, token: str, *, base: str = "https://api.telegram.org", opener=urllib.request.urlopen):
        self._token = token
        self.base = base.rstrip("/")
        self._opener = opener

    def _clean(self, text: str) -> str:
        return text.replace(self._token, "<token>")

    def call(self, method: str, params: dict | None = None, *, timeout: float = 15):
        request = urllib.request.Request(
            f"{self.base}/bot{self._token}/{method}", data=json.dumps(params or {}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with self._opener(request, timeout=timeout) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                body = json.load(e)
            except ValueError:
                raise TelegramError(e.code, "unreadable answer") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TelegramError(0, self._clean(str(e))) from None  # no URL (with token) in the chain
        if not body.get("ok"):
            raise TelegramError(int(body.get("error_code", 0)), self._clean(str(body.get("description", ""))),
                               (body.get("parameters") or {}).get("retry_after"))
        return body["result"]


# ---------------------------------------------------------------- parsing updates


def _utf16_piece(text: str, begin: int, length: int) -> str:
    """Telegram counts entities in UTF-16 units, Python in characters."""
    b = text.encode("utf-16-le")
    return b[begin * 2:(begin + length) * 2].decode("utf-16-le", errors="ignore")


def to_message(update: dict, bot_name: str, bot_id: int) -> Message | None:
    """A text message in a private chat, or in a group only if it is addressed to Vör (mention,
    reply to a message from Vör or a command with @name)."""
    m = update.get("message")
    if not isinstance(m, dict) or not isinstance(m.get("text"), str):
        return None
    chat = m.get("chat") or {}
    kind = chat.get("type")
    from_id = m.get("from") or {}
    if kind not in ("private", "group", "supergroup") or from_id.get("is_bot") or "id" not in chat:
        return None
    text = m["text"]
    sender = from_id.get("first_name") or from_id.get("username") or ""
    if kind == "private":
        return Message("telegram", str(chat["id"]), text, sender=sender, chat_type="private", label=sender)

    name = "@" + bot_name.lower()
    first = text.split()[0].lower() if text.split() else ""
    if text.startswith("/"):
        targeted = first.endswith(name)  # a command without @name is for all bots in the group
    else:
        targeted = any(
            e.get("type") == "mention" and _utf16_piece(text, e["offset"], e["length"]).lower() == name
            for e in m.get("entities") or [] if "offset" in e and "length" in e
        ) or ((m.get("reply_to_message") or {}).get("from") or {}).get("id") == bot_id
    if not targeted:
        return None
    text = re.sub(re.escape(name), "", text, flags=re.IGNORECASE).strip()
    return Message("telegram", str(chat["id"]), text, sender=sender, chat_type="group",
                   label=chat.get("title") or str(chat["id"]))


def split_up(text: str, limit: int = MAX_CHAR) -> list[str]:
    """Cut a long answer at a blank line, a line break or a space."""
    text = text.strip()
    parts = []
    while len(text) > limit:
        piece = text[:limit]
        for separator in ("\n\n", "\n", " "):
            i = piece.rfind(separator)
            if i > limit // 2:
                break
        else:
            i = limit
        parts.append(text[:i].rstrip())
        text = text[i:].lstrip()
    return [*parts, text] if text else parts


# ---------------------------------------------------------------- the loop


class TelegramBridge:
    def __init__(self, api: TelegramApi, bridge: Bridge, *, parallel: int = 2, log: Callable[[str], None] | None = None,
                 now: Callable[[], float] = time.time):
        self.api, self.bridge, self.now = api, bridge, now
        self.log = log or bridge.log
        self.parallel = parallel
        self.bot_name, self.bot_id = "", 0

    def start(self) -> dict:
        """Who am I, and does the chat from vor.env belong to the owner? (only if `me` has no chat yet)"""
        me = self.api.call("getMe")
        self.bot_name, self.bot_id = me["username"], me["id"]
        chat = self.bridge.basis_env.get("TELEGRAM_CHAT_ID")
        if chat:
            try:
                if self.bridge.k.ensure_owner("telegram", chat):
                    self.log(f"bridge: own chat linked to 'me' (from {self.bridge.inst['paths']['env']})")
            except Exception as e:  # a messy env must not block starting
                self.log(f"bridge: own chat not linked: {e}")
        return me

    # ------------------------------------------------------------ one update

    def handle(self, update: dict) -> None:
        try:
            b = to_message(update, self.bot_name, self.bot_id)
            if b is None:
                return
            m = update["message"]
            if self.now() - m.get("date", self.now()) > OLD_AFTER_SECONDEN:
                self.log(f"bridge: old message from {b.key} skipped")
                return
            known = self.bridge.k.profile_of(b.channel, b.chat_id) is not None
            plain = known and not b.text.lstrip().startswith("/")
            if plain:
                self._reaction(b.chat_id, m.get("message_id"))
            stop = threading.Event()
            if plain:
                threading.Thread(target=self._types, args=(b.chat_id, stop), daemon=True).start()
            try:
                answers = self.bridge.process(b)
            finally:
                stop.set()
            self._send(answers, reply_on=(b.chat_id, m.get("message_id")) if b.chat_type == "group" else None)
        except Exception as e:  # one broken update must never stop the loop
            self.log(f"bridge: error on an update: {type(e).__name__}: {self.api._clean(str(e))[:200]}")

    def _reaction(self, chat_id: str, message_id) -> None:
        if message_id is None:
            return
        try:
            self.api.call("setMessageReaction", {"chat_id": chat_id, "message_id": message_id,
                                                    "reaction": [{"type": "emoji", "emoji": REACTION}]})
        except TelegramError:
            pass

    def _types(self, chat_id: str, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.api.call("sendChatAction", {"chat_id": chat_id, "action": "typing"})
            except TelegramError:
                return
            stop.wait(TYPES_EVERY)

    def _send(self, answers: list[Answer], reply_on: tuple[str, int] | None = None) -> None:
        for a in answers:
            if a.channel != "telegram":
                continue
            for i, piece in enumerate(split_up(a.text)):
                params: dict = {"chat_id": a.chat_id, "text": piece}
                if i == 0 and reply_on and reply_on[0] == a.chat_id and reply_on[1] is not None:
                    params["reply_parameters"] = {"message_id": reply_on[1], "allow_sending_without_reply": True}
                try:
                    self.api.call("sendMessage", params)
                except TelegramError as e:
                    self.log(f"bridge: sending to {a.channel}:{a.chat_id} failed: {e}")
                    break

    # ------------------------------------------------------------ the loop

    def run(self, stop: threading.Event) -> None:
        me = self.start()
        self.log(f"bridge: listening as @{me['username']}")
        offset: int | None = None
        wait = 1.0
        with ThreadPoolExecutor(max_workers=self.parallel) as pool:
            while not stop.is_set():
                params: dict = {"timeout": 30, "allowed_updates": ["message"]}
                if offset is not None:
                    params["offset"] = offset
                try:
                    updates = self.api.call("getUpdates", params, timeout=45)
                    wait = 1.0
                except TelegramError as e:
                    if e.code == 409:
                        self.log("bridge: another process also reads this bot (is the plugin or `vor-agent` still running?)")
                    else:
                        self.log(f"bridge: fetching failed: {e}")
                    stop.wait(e.retry_after or wait)
                    wait = min(wait * 2, 60.0)
                    continue
                for u in updates:
                    offset = u["update_id"] + 1  # confirm immediately: a message that crashes the model does not come back
                    pool.submit(self.handle, u)
