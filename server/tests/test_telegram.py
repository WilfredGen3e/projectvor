"""Telegram voor de brug: updates ontleden, verzenden en de lus. Zonder netwerk."""

import io
import json
import threading
import urllib.error

import pytest
from test_brug import GEZIN, OWNER, Klok, NepUitvoerder, opzet  # noqa: F401  (opzet is een fixture)

from vor_mcp.telegram import (OUD_NA_SECONDEN, TelegramApi, TelegramBrug, TelegramFout, naar_bericht, opsplitsen)

BOT, BOT_ID = "vor_thuis_bot", 999
TOKEN = "123456789:AAH-geheim-token-geheim-token-geheim-xx"


def upd(tekst, chat=OWNER, type_="private", van="Alex", id_=1, entities=None, reply_van=None, datum=None, **extra):
    m = {"message_id": id_, "date": datum or 1_000_000, "text": tekst, "chat": {"id": int(chat), "type": type_,
         "title": "Thuis"} if type_ != "private" else {"id": int(chat), "type": type_},
         "from": {"id": 5, "first_name": van, "is_bot": False}}
    if entities:
        m["entities"] = entities
    if reply_van is not None:
        m["reply_to_message"] = {"from": {"id": reply_van}}
    m.update(extra)
    return {"update_id": id_, "message": m}


# ---------------------------------------------------------------- de API


def antwoord(body, code=200):
    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    return R(json.dumps(body).encode())


def test_api_ok_fout_en_token_wordt_nooit_getoond():
    api = TelegramApi(TOKEN, opener=lambda v, timeout: antwoord({"ok": True, "result": {"id": 1}}))
    assert api.aanroep("getMe") == {"id": 1}

    api = TelegramApi(TOKEN, opener=lambda v, timeout: antwoord(
        {"ok": False, "error_code": 429, "description": f"Too Many {TOKEN}", "parameters": {"retry_after": 7}}))
    with pytest.raises(TelegramFout) as e:
        api.aanroep("sendMessage")
    assert e.value.code == 429 and e.value.retry_after == 7 and TOKEN not in str(e.value)

    def stuk(v, timeout):
        raise urllib.error.URLError(f"kan {v.full_url} niet bereiken")
    with pytest.raises(TelegramFout) as e:
        TelegramApi(TOKEN, opener=stuk).aanroep("getMe")
    assert e.value.code == 0 and TOKEN not in str(e.value) and e.value.__cause__ is None

    def http(v, timeout):
        raise urllib.error.HTTPError(v.full_url, 401, "x", {}, io.BytesIO(
            json.dumps({"ok": False, "error_code": 401, "description": "Unauthorized"}).encode()))
    with pytest.raises(TelegramFout) as e:
        TelegramApi(TOKEN, opener=http).aanroep("getMe")
    assert e.value.code == 401


# ---------------------------------------------------------------- ontleden


def test_privechat_is_altijd_voor_vor():
    b = naar_bericht(upd("Hoi"), BOT, BOT_ID)
    assert (b.chat_id, b.chat_type, b.afzender, b.tekst) == (OWNER, "prive", "Alex", "Hoi")


def test_groep_alleen_bij_vermelding_antwoord_of_commando_met_naam():
    assert naar_bericht(upd("gewoon kletsen", GEZIN, "supergroup"), BOT, BOT_ID) is None
    assert naar_bericht(upd("/stop", GEZIN, "supergroup"), BOT, BOT_ID) is None  # voor alle bots: niet voor ons
    b = naar_bericht(upd(f"/stop@{BOT}", GEZIN, "supergroup"), BOT, BOT_ID)
    assert b.tekst == "/stop" and b.chat_type == "groep" and b.label == "Thuis"
    b = naar_bericht(upd(f"@{BOT} wat eten we?", GEZIN, "group",
                         entities=[{"type": "mention", "offset": 0, "length": len(BOT) + 1}]), BOT, BOT_ID)
    assert b.tekst == "wat eten we?"
    assert naar_bericht(upd("en dan?", GEZIN, "group", reply_van=BOT_ID), BOT, BOT_ID).tekst == "en dan?"
    assert naar_bericht(upd("en dan?", GEZIN, "group", reply_van=12345), BOT, BOT_ID) is None
    # Een vermelding van een andere bot of persoon telt niet.
    assert naar_bericht(upd("@iemand_anders hoi", GEZIN, "group",
                            entities=[{"type": "mention", "offset": 0, "length": 14}]), BOT, BOT_ID) is None


def test_vermelding_na_emoji_gebruikt_utf16_posities():
    tekst = f"😀 @{BOT} hoi"       # de emoji telt als twee UTF-16-eenheden
    b = naar_bericht(upd(tekst, GEZIN, "group", entities=[{"type": "mention", "offset": 3, "length": len(BOT) + 1}]),
                     BOT, BOT_ID)
    assert b is not None and b.tekst == "😀  hoi"


def test_negeert_bots_media_en_andere_chats():
    assert naar_bericht({"update_id": 1, "message": {"chat": {"id": 1, "type": "private"}, "photo": []}}, BOT, BOT_ID) is None
    u = upd("hoi")
    u["message"]["from"]["is_bot"] = True
    assert naar_bericht(u, BOT, BOT_ID) is None
    assert naar_bericht(upd("hoi", type_="channel"), BOT, BOT_ID) is None
    assert naar_bericht({"update_id": 1, "edited_message": {}}, BOT, BOT_ID) is None
    assert naar_bericht({"update_id": 1}, BOT, BOT_ID) is None


def test_opsplitsen():
    assert opsplitsen("kort") == ["kort"] and opsplitsen("   ") == []
    tekst = "\n\n".join(f"Alinea {i} " + "x" * 300 for i in range(30))
    delen = opsplitsen(tekst, 1000)
    assert all(len(d) <= 1000 for d in delen) and len(delen) > 5
    assert "".join(delen).replace("\n", "").replace(" ", "") == tekst.replace("\n", "").replace(" ", "")
    harde = opsplitsen("y" * 2500, 1000)
    assert [len(d) for d in harde] == [1000, 1000, 500]


# ---------------------------------------------------------------- de brug aan Telegram


class NepApi:
    def __init__(self):
        self.calls, self.updates = [], []

    def _schoon(self, t):
        return t.replace(TOKEN, "<token>")

    def aanroep(self, methode, params=None, *, timeout=15):
        self.calls.append((methode, params))
        if methode == "getMe":
            return {"id": BOT_ID, "username": BOT}
        if methode == "getUpdates":
            if not self.updates:
                raise TelegramFout(409, "Conflict: terminated by other getUpdates request", 0.01)
            r = self.updates.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        return True

    def methodes(self, naam):
        return [p for m, p in self.calls if m == naam]


@pytest.fixture
def tg(opzet):  # noqa: F811
    brug, k, uitv, klok, inst, logs = opzet
    api = NepApi()
    t = TelegramBrug(api, brug, parallel=1, log=logs.append, nu=lambda: 1_000_000 + 5)
    t.bot_naam, t.bot_id = BOT, BOT_ID
    return t, api, brug, k, uitv, logs


def test_bekende_chat_krijgt_reactie_typen_en_antwoord(tg):
    t, api, brug, k, uitv, logs = tg
    t.behandel(upd("Hoi Vör"))
    assert api.methodes("setMessageReaction")[0]["reaction"] == [{"type": "emoji", "emoji": "👀"}]
    assert api.methodes("sendChatAction")
    verzonden = api.methodes("sendMessage")
    assert verzonden == [{"chat_id": OWNER, "text": "antwoord 1"}]  # privé: geen reply-draad


def test_in_een_groep_antwoordt_vor_als_reply(tg):
    t, api, brug, k, uitv, logs = tg
    k.koppel_direct("gezin", "telegram", GEZIN)
    t.behandel(upd(f"@{BOT} hoi", GEZIN, "supergroup", id_=77,
                   entities=[{"type": "mention", "offset": 0, "length": len(BOT) + 1}]))
    p = api.methodes("sendMessage")[0]
    assert p["chat_id"] == GEZIN and p["reply_parameters"]["message_id"] == 77


def test_onbekende_chat_ziet_geen_reactie_geen_typen_en_krijgt_niets(tg):
    t, api, brug, k, uitv, logs = tg
    t.behandel(upd("hallo?", "555"))
    assert [m for m, _ in api.calls] == []
    assert uitv.aanroepen == []


def test_koppelverzoek_gaat_naar_eigenaar_en_aanvrager(tg):
    t, api, brug, k, uitv, logs = tg
    k.open_venster("gezin")
    t.behandel(upd("hoi allemaal", GEZIN, "supergroup", id_=3, entities=[], reply_van=BOT_ID))
    gestuurd = {p["chat_id"]: p["text"] for p in api.methodes("sendMessage")}
    assert set(gestuurd) == {OWNER, GEZIN} and "/ja" in gestuurd[OWNER] and "doorgegeven" in gestuurd[GEZIN]
    assert api.methodes("setMessageReaction") == [] and api.methodes("sendChatAction") == []


def test_commando_krijgt_geen_reactie_en_oud_bericht_wordt_overgeslagen(tg):
    t, api, brug, k, uitv, logs = tg
    t.behandel(upd("/stop"))
    assert api.methodes("setMessageReaction") == [] and "Gepauzeerd" in api.methodes("sendMessage")[0]["text"]
    brug._pauze.unlink()
    api.calls.clear()
    t.behandel(upd("oud bericht", datum=1_000_000 - OUD_NA_SECONDEN - 10))
    assert api.calls == [] and any("oud bericht" in m for m in logs)


def test_lang_antwoord_wordt_in_stukken_verstuurd(tg):
    t, api, brug, k, uitv, logs = tg
    from vor_mcp.brug import Resultaat
    uitv.volgende = [Resultaat(tekst="woord " * 2000, sessie="s9")]
    t.behandel(upd("schrijf veel"))
    stukken = api.methodes("sendMessage")
    assert len(stukken) >= 3 and all(len(p["text"]) <= 4000 for p in stukken)


def test_fout_in_een_update_stopt_niets_en_lekt_geen_token(tg):
    t, api, brug, k, uitv, logs = tg
    brug.verwerk = lambda b: (_ for _ in ()).throw(RuntimeError(f"kapot {TOKEN}"))
    t.behandel(upd("hoi"))     # geen exception
    assert any("fout bij een update" in m for m in logs) and not any(TOKEN in m for m in logs)


def test_versturen_dat_mislukt_wordt_gelogd(tg):
    t, api, brug, k, uitv, logs = tg
    orig = api.aanroep

    def faal(methode, params=None, *, timeout=15):
        if methode == "sendMessage":
            raise TelegramFout(403, "bot was blocked")
        return orig(methode, params, timeout=timeout)
    api.aanroep = faal
    t.behandel(upd("hoi"))
    assert any("mislukt" in m for m in logs)


def test_start_koppelt_de_eigen_chat_uit_de_omgeving_eenmalig(tmp_path, opzet):
    brug, k, uitv, klok, inst, logs = opzet
    brug.basis_env["TELEGRAM_CHAT_ID"] = "4242"
    api = NepApi()
    t = TelegramBrug(api, brug, log=logs.append)
    assert t.start()["username"] == BOT and t.bot_id == BOT_ID
    assert k.profiel_van("telegram", "4242") is None      # `ik` heeft al een chat: geen tweede stilletjes


def test_lus_bevestigt_updates_en_herstelt_na_conflict(tg):
    t, api, brug, k, uitv, logs = tg
    stop = threading.Event()
    api.updates = [[upd("een", id_=10)], TelegramFout(409, "Conflict", 0.01), [upd("twee", id_=11)]]
    orig = api.aanroep
    gezien = []

    def let_op(methode, params=None, *, timeout=15):
        if methode == "getUpdates":
            gezien.append(dict(params))      # tellen vóór de aanroep: ook een conflict is een poging
            if len(gezien) >= 4:
                stop.set()
        return orig(methode, params, timeout=timeout)
    api.aanroep = let_op
    t.draai(stop)
    assert gezien[0].get("offset") is None and gezien[1]["offset"] == 11 and gezien[2]["offset"] == 11
    assert any("ander proces" in m for m in logs)
    assert [p["text"] for p in api.methodes("sendMessage")] == ["antwoord 1", "antwoord 2"]
    assert gezien[0]["allowed_updates"] == ["message"]
