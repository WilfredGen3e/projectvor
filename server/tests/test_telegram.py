"""Telegram for the bridge: parsing updates, sending and the loop. Without network."""

import io
import json
import threading
import urllib.error

import pytest
from test_bridge import FAMILY, OWNER, Clock, FakeRunner, scaffold  # noqa: F401  (scaffold is a fixture)

from vor_mcp.telegram import (OLD_AFTER_SECONDS, TelegramApi, TelegramBridge, TelegramError, to_message, split_up)

BOT, BOT_ID = "vor_test_bot", 999
TOKEN = "123456789:AAH-secret-token-secret-token-secret-xx"


def upd(text, chat=OWNER, type_="private", from_id="Alex", id_=1, entities=None, reply_of=None, date=None, **extra):
    m = {"message_id": id_, "date": date or 1_000_000, "text": text, "chat": {"id": int(chat), "type": type_,
         "title": "Home"} if type_ != "private" else {"id": int(chat), "type": type_},
         "from": {"id": 5, "first_name": from_id, "is_bot": False}}
    if entities:
        m["entities"] = entities
    if reply_of is not None:
        m["reply_to_message"] = {"from": {"id": reply_of}}
    m.update(extra)
    return {"update_id": id_, "message": m}


# ---------------------------------------------------------------- the API


def answer(body, code=200):
    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    return R(json.dumps(body).encode())


def test_api_ok_error_and_token_becomes_never_shown():
    api = TelegramApi(TOKEN, opener=lambda v, timeout: answer({"ok": True, "result": {"id": 1}}))
    assert api.call("getMe") == {"id": 1}

    api = TelegramApi(TOKEN, opener=lambda v, timeout: answer(
        {"ok": False, "error_code": 429, "description": f"Too Many {TOKEN}", "parameters": {"retry_after": 7}}))
    with pytest.raises(TelegramError) as e:
        api.call("sendMessage")
    assert e.value.code == 429 and e.value.retry_after == 7 and TOKEN not in str(e.value)

    def piece(v, timeout):
        raise urllib.error.URLError(f"cannot reach {v.full_url}")
    with pytest.raises(TelegramError) as e:
        TelegramApi(TOKEN, opener=piece).call("getMe")
    assert e.value.code == 0 and TOKEN not in str(e.value) and e.value.__cause__ is None

    def http(v, timeout):
        raise urllib.error.HTTPError(v.full_url, 401, "x", {}, io.BytesIO(
            json.dumps({"ok": False, "error_code": 401, "description": "Unauthorized"}).encode()))
    with pytest.raises(TelegramError) as e:
        TelegramApi(TOKEN, opener=http).call("getMe")
    assert e.value.code == 401


# ---------------------------------------------------------------- ontleden


def test_private_chat_is_always_for_vor():
    b = to_message(upd("Hoi"), BOT, BOT_ID)
    assert (b.chat_id, b.chat_type, b.sender, b.text) == (OWNER, "private", "Alex", "Hoi")


def test_group_only_update_mention_answer_of_commando_with_name():
    assert to_message(upd("gewoon kletsen", FAMILY, "supergroup"), BOT, BOT_ID) is None
    assert to_message(upd("/stop", FAMILY, "supergroup"), BOT, BOT_ID) is None  # for all bots: not for us
    b = to_message(upd(f"/stop@{BOT}", FAMILY, "supergroup"), BOT, BOT_ID)
    assert b.text == "/stop" and b.chat_type == "group" and b.label == "Home"
    b = to_message(upd(f"@{BOT} what are we eating?", FAMILY, "group",
                         entities=[{"type": "mention", "offset": 0, "length": len(BOT) + 1}]), BOT, BOT_ID)
    assert b.text == "what are we eating?"
    assert to_message(upd("and then?", FAMILY, "group", reply_of=BOT_ID), BOT, BOT_ID).text == "and then?"
    assert to_message(upd("and then?", FAMILY, "group", reply_of=12345), BOT, BOT_ID) is None
    # A mention of another bot or person does not count.
    assert to_message(upd("@someone_else hi", FAMILY, "group",
                            entities=[{"type": "mention", "offset": 0, "length": 14}]), BOT, BOT_ID) is None


def test_mention_after_emoji_used_utf16_posities():
    text = f"😀 @{BOT} hi"       # the emoji counts as two UTF-16 units
    b = to_message(upd(text, FAMILY, "group", entities=[{"type": "mention", "offset": 3, "length": len(BOT) + 1}]),
                     BOT, BOT_ID)
    assert b is not None and b.text == "😀  hi"


def test_ignores_bots_media_and_other_chats():
    assert to_message({"update_id": 1, "message": {"chat": {"id": 1, "type": "private"}, "photo": []}}, BOT, BOT_ID) is None
    u = upd("hi")
    u["message"]["from"]["is_bot"] = True
    assert to_message(u, BOT, BOT_ID) is None
    assert to_message(upd("hi", type_="channel"), BOT, BOT_ID) is None
    assert to_message({"update_id": 1, "edited_message": {}}, BOT, BOT_ID) is None
    assert to_message({"update_id": 1}, BOT, BOT_ID) is None


def test_split_up():
    assert split_up("short") == ["short"] and split_up("   ") == []
    text = "\n\n".join(f"Alinea {i} " + "x" * 300 for i in range(30))
    parts = split_up(text, 1000)
    assert all(len(d) <= 1000 for d in parts) and len(parts) > 5
    assert "".join(parts).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")
    harde = split_up("y" * 2500, 1000)
    assert [len(d) for d in harde] == [1000, 1000, 500]


# ---------------------------------------------------------------- the bridge on Telegram


class FakeApi:
    def __init__(self):
        self.calls, self.updates = [], []

    def _clean(self, t):
        return t.replace(TOKEN, "<token>")

    def call(self, method, params=None, *, timeout=15):
        self.calls.append((method, params))
        if method == "getMe":
            return {"id": BOT_ID, "username": BOT}
        if method == "getUpdates":
            if not self.updates:
                raise TelegramError(409, "Conflict: terminated by other getUpdates request", 0.01)
            r = self.updates.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return True

    def methodes(self, name):
        return [p for m, p in self.calls if m == name]


@pytest.fixture
def tg(scaffold):  # noqa: F811
    bridge, k, runner_, clock, inst, logs = scaffold
    api = FakeApi()
    t = TelegramBridge(api, bridge, parallel=1, log=logs.append, now=lambda: 1_000_000 + 5)
    t.bot_name, t.bot_id = BOT, BOT_ID
    return t, api, bridge, k, runner_, logs


def test_known_chat_gets_reaction_types_and_answer(tg):
    t, api, bridge, k, runner_, logs = tg
    t.handle(upd("Hoi Vör"))
    assert api.methodes("setMessageReaction")[0]["reaction"] == [{"type": "emoji", "emoji": "👀"}]
    assert api.methodes("sendChatAction")
    sent_msgs = api.methodes("sendMessage")
    assert sent_msgs == [{"chat_id": OWNER, "text": "answer 1"}]  # private: no reply thread


def test_in_a_group_answers_vor_if_reply(tg):
    t, api, bridge, k, runner_, logs = tg
    k.link_direct("family", "telegram", FAMILY)
    t.handle(upd(f"@{BOT} hi", FAMILY, "supergroup", id_=77,
                   entities=[{"type": "mention", "offset": 0, "length": len(BOT) + 1}]))
    p = api.methodes("sendMessage")[0]
    assert p["chat_id"] == FAMILY and p["reply_parameters"]["message_id"] == 77


def test_unknown_chat_sees_no_reaction_no_types_and_gets_nothing(tg):
    t, api, bridge, k, runner_, logs = tg
    t.handle(upd("hallo?", "555"))
    assert [m for m, _ in api.calls] == []
    assert runner_.calls == []


def test_link_request_goes_to_owner_and_requester(tg):
    t, api, bridge, k, runner_, logs = tg
    k.open_window("family")
    t.handle(upd("hi everyone", FAMILY, "supergroup", id_=3, entities=[], reply_of=BOT_ID))
    sent = {p["chat_id"]: p["text"] for p in api.methodes("sendMessage")}
    assert set(sent) == {OWNER, FAMILY} and "/yes" in sent[OWNER] and "passed on" in sent[FAMILY]
    assert api.methodes("setMessageReaction") == [] and api.methodes("sendChatAction") == []


def test_commando_gets_no_reaction_and_old_message_becomes_skipped(tg):
    t, api, bridge, k, runner_, logs = tg
    t.handle(upd("/stop"))
    assert api.methodes("setMessageReaction") == [] and "Paused" in api.methodes("sendMessage")[0]["text"]
    bridge._pause.unlink()
    api.calls.clear()
    t.handle(upd("old message", date=1_000_000 - OLD_AFTER_SECONDS - 10))
    assert api.calls == [] and any("old message" in m for m in logs)


def test_long_answer_becomes_in_pieces_sent(tg):
    t, api, bridge, k, runner_, logs = tg
    from vor_mcp.bridge import Result
    runner_.next_ = [Result(text="woord " * 2000, session="s9")]
    t.handle(upd("schrijf veel"))
    stukken = api.methodes("sendMessage")
    assert len(stukken) >= 3 and all(len(p["text"]) <= 4000 for p in stukken)


def test_error_in_a_update_stops_nothing_and_leaks_no_token(tg):
    t, api, bridge, k, runner_, logs = tg
    bridge.process = lambda b: (_ for _ in ()).throw(RuntimeError(f"kapot {TOKEN}"))
    t.handle(upd("hi"))     # no exception
    assert any("error on an update" in m for m in logs) and not any(TOKEN in m for m in logs)


def test_send_that_failed_becomes_logged(tg):
    t, api, bridge, k, runner_, logs = tg
    orig = api.call

    def fail(method, params=None, *, timeout=15):
        if method == "sendMessage":
            raise TelegramError(403, "bot was blocked")
        return orig(method, params, timeout=timeout)
    api.call = fail
    t.handle(upd("hi"))
    assert any("failed" in m for m in logs)


def test_start_links_the_own_chat_from_the_environment_once(tmp_path, scaffold):  # noqa: F811  (fixture)
    bridge, k, runner_, clock, inst, logs = scaffold
    bridge.base_env["TELEGRAM_CHAT_ID"] = "4242"
    api = FakeApi()
    t = TelegramBridge(api, bridge, log=logs.append)
    assert t.start()["username"] == BOT and t.bot_id == BOT_ID
    assert k.profile_of("telegram", "4242") is None      # `me` already has a chat: no second one silently


def test_lus_confirms_updates_and_restores_after_conflict(tg):
    t, api, bridge, k, runner_, logs = tg
    stop = threading.Event()
    api.updates = [[upd("one", id_=10)], TelegramError(409, "Conflict", 0.01), [upd("two", id_=11)]]
    orig = api.call
    seen = []

    def let_on(method, params=None, *, timeout=15):
        if method == "getUpdates":
            seen.append(dict(params))      # count before the call: a conflict is an attempt too
            if len(seen) >= 4:
                stop.set()
        return orig(method, params, timeout=timeout)
    api.call = let_on
    t.run(stop)
    assert seen[0].get("offset") is None and seen[1]["offset"] == 11 and seen[2]["offset"] == 11
    assert any("another process" in m for m in logs)
    assert [p["text"] for p in api.methodes("sendMessage")] == ["answer 1", "answer 2"]
    assert seen[0]["allowed_updates"] == ["message"]
