"""Telegram voor de brug (ADR 0007): berichten ophalen en versturen met alleen de standaardbibliotheek.

`TelegramApi` praat met de Bot API. `naar_bericht` maakt van een update een `Bericht` (of niets). `TelegramBrug`
haalt updates op met lange polling (uitgaand, geen open poort), laat de `Brug` ze verwerken en stuurt de
antwoorden terug. Typ-indicator en reactie krijgen alleen chats die al gekoppeld zijn, zodat een onbekende chat
niet kan zien dat er iets luistert.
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

from .brug import Antwoord, Bericht, Brug

MAX_TEKEN = 4000            # Telegram weigert meer dan 4096 per bericht
OUD_NA_SECONDEN = 15 * 60   # berichten van voor een stilstand worden niet meer beantwoord
TYPEN_ELKE = 4.0
REACTIE = "👀"


class TelegramFout(Exception):
    def __init__(self, code: int, beschrijving: str, retry_after: int | None = None):
        super().__init__(f"Telegram {code}: {beschrijving}")
        self.code, self.beschrijving, self.retry_after = code, beschrijving, retry_after


class TelegramApi:
    def __init__(self, token: str, *, basis: str = "https://api.telegram.org", opener=urllib.request.urlopen):
        self._token = token
        self.basis = basis.rstrip("/")
        self._opener = opener

    def _schoon(self, tekst: str) -> str:
        return tekst.replace(self._token, "<token>")

    def aanroep(self, methode: str, params: dict | None = None, *, timeout: float = 15):
        verzoek = urllib.request.Request(
            f"{self.basis}/bot{self._token}/{methode}", data=json.dumps(params or {}).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with self._opener(verzoek, timeout=timeout) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            try:
                body = json.load(e)
            except ValueError:
                raise TelegramFout(e.code, "onleesbaar antwoord") from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TelegramFout(0, self._schoon(str(e))) from None  # geen URL (met token) in de keten
        if not body.get("ok"):
            raise TelegramFout(int(body.get("error_code", 0)), self._schoon(str(body.get("description", ""))),
                               (body.get("parameters") or {}).get("retry_after"))
        return body["result"]


# ---------------------------------------------------------------- updates ontleden


def _utf16_stuk(tekst: str, begin: int, lengte: int) -> str:
    """Telegram telt entiteiten in UTF-16-eenheden, Python in tekens."""
    b = tekst.encode("utf-16-le")
    return b[begin * 2:(begin + lengte) * 2].decode("utf-16-le", errors="ignore")


def naar_bericht(update: dict, bot_naam: str, bot_id: int) -> Bericht | None:
    """Een tekstbericht in een privéchat, of in een groep alleen als het tot Vör gericht is (vermelding,
    antwoord op een bericht van Vör of een commando met @naam)."""
    m = update.get("message")
    if not isinstance(m, dict) or not isinstance(m.get("text"), str):
        return None
    chat = m.get("chat") or {}
    soort = chat.get("type")
    van = m.get("from") or {}
    if soort not in ("private", "group", "supergroup") or van.get("is_bot") or "id" not in chat:
        return None
    tekst = m["text"]
    afzender = van.get("first_name") or van.get("username") or ""
    if soort == "private":
        return Bericht("telegram", str(chat["id"]), tekst, afzender=afzender, chat_type="prive", label=afzender)

    naam = "@" + bot_naam.lower()
    eerste = tekst.split()[0].lower() if tekst.split() else ""
    if tekst.startswith("/"):
        gericht = eerste.endswith(naam)  # een commando zonder @naam is voor alle bots in de groep
    else:
        gericht = any(
            e.get("type") == "mention" and _utf16_stuk(tekst, e["offset"], e["length"]).lower() == naam
            for e in m.get("entities") or [] if "offset" in e and "length" in e
        ) or ((m.get("reply_to_message") or {}).get("from") or {}).get("id") == bot_id
    if not gericht:
        return None
    tekst = re.sub(re.escape(naam), "", tekst, flags=re.IGNORECASE).strip()
    return Bericht("telegram", str(chat["id"]), tekst, afzender=afzender, chat_type="groep",
                   label=chat.get("title") or str(chat["id"]))


def opsplitsen(tekst: str, limiet: int = MAX_TEKEN) -> list[str]:
    """Knip een lang antwoord bij een lege regel, een regeleinde of een spatie."""
    tekst = tekst.strip()
    delen = []
    while len(tekst) > limiet:
        stuk = tekst[:limiet]
        for scheiding in ("\n\n", "\n", " "):
            i = stuk.rfind(scheiding)
            if i > limiet // 2:
                break
        else:
            i = limiet
        delen.append(tekst[:i].rstrip())
        tekst = tekst[i:].lstrip()
    return [*delen, tekst] if tekst else delen


# ---------------------------------------------------------------- de lus


class TelegramBrug:
    def __init__(self, api: TelegramApi, brug: Brug, *, parallel: int = 2, log: Callable[[str], None] | None = None,
                 nu: Callable[[], float] = time.time):
        self.api, self.brug, self.nu = api, brug, nu
        self.log = log or brug.log
        self.parallel = parallel
        self.bot_naam, self.bot_id = "", 0

    def start(self) -> dict:
        """Wie ben ik, en hoort de chat uit vor.env bij de eigenaar? (alleen als `ik` nog geen chat heeft)"""
        ik = self.api.aanroep("getMe")
        self.bot_naam, self.bot_id = ik["username"], ik["id"]
        chat = self.brug.basis_env.get("TELEGRAM_CHAT_ID")
        if chat:
            try:
                if self.brug.k.zorg_eigenaar("telegram", chat):
                    self.log(f"brug: eigen chat gekoppeld aan 'ik' (uit {self.brug.inst['paden']['env']})")
            except Exception as e:  # een rommelige env mag het starten niet blokkeren
                self.log(f"brug: eigen chat niet gekoppeld: {e}")
        return ik

    # ------------------------------------------------------------ één update

    def behandel(self, update: dict) -> None:
        try:
            b = naar_bericht(update, self.bot_naam, self.bot_id)
            if b is None:
                return
            m = update["message"]
            if self.nu() - m.get("date", self.nu()) > OUD_NA_SECONDEN:
                self.log(f"brug: oud bericht van {b.sleutel} overgeslagen")
                return
            bekend = self.brug.k.profiel_van(b.kanaal, b.chat_id) is not None
            gewoon = bekend and not b.tekst.lstrip().startswith("/")
            if gewoon:
                self._reactie(b.chat_id, m.get("message_id"))
            stop = threading.Event()
            if gewoon:
                threading.Thread(target=self._typen, args=(b.chat_id, stop), daemon=True).start()
            try:
                antwoorden = self.brug.verwerk(b)
            finally:
                stop.set()
            self._stuur(antwoorden, reply_aan=(b.chat_id, m.get("message_id")) if b.chat_type == "groep" else None)
        except Exception as e:  # één kapotte update mag de lus nooit stoppen
            self.log(f"brug: fout bij een update: {type(e).__name__}: {self.api._schoon(str(e))[:200]}")

    def _reactie(self, chat_id: str, bericht_id) -> None:
        if bericht_id is None:
            return
        try:
            self.api.aanroep("setMessageReaction", {"chat_id": chat_id, "message_id": bericht_id,
                                                    "reaction": [{"type": "emoji", "emoji": REACTIE}]})
        except TelegramFout:
            pass

    def _typen(self, chat_id: str, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.api.aanroep("sendChatAction", {"chat_id": chat_id, "action": "typing"})
            except TelegramFout:
                return
            stop.wait(TYPEN_ELKE)

    def _stuur(self, antwoorden: list[Antwoord], reply_aan: tuple[str, int] | None = None) -> None:
        for a in antwoorden:
            if a.kanaal != "telegram":
                continue
            for i, stuk in enumerate(opsplitsen(a.tekst)):
                params: dict = {"chat_id": a.chat_id, "text": stuk}
                if i == 0 and reply_aan and reply_aan[0] == a.chat_id and reply_aan[1] is not None:
                    params["reply_parameters"] = {"message_id": reply_aan[1], "allow_sending_without_reply": True}
                try:
                    self.api.aanroep("sendMessage", params)
                except TelegramFout as e:
                    self.log(f"brug: versturen naar {a.kanaal}:{a.chat_id} mislukt: {e}")
                    break

    # ------------------------------------------------------------ de lus

    def draai(self, stop: threading.Event) -> None:
        ik = self.start()
        self.log(f"brug: luistert als @{ik['username']}")
        offset: int | None = None
        wacht = 1.0
        with ThreadPoolExecutor(max_workers=self.parallel) as pool:
            while not stop.is_set():
                params: dict = {"timeout": 30, "allowed_updates": ["message"]}
                if offset is not None:
                    params["offset"] = offset
                try:
                    updates = self.api.aanroep("getUpdates", params, timeout=45)
                    wacht = 1.0
                except TelegramFout as e:
                    if e.code == 409:
                        self.log("brug: een ander proces leest deze bot ook (draait de plugin of `vor-agent` nog?)")
                    else:
                        self.log(f"brug: ophalen mislukt: {e}")
                    stop.wait(e.retry_after or wacht)
                    wacht = min(wacht * 2, 60.0)
                    continue
                for u in updates:
                    offset = u["update_id"] + 1  # meteen bevestigen: een bericht dat het model laat crashen keert niet terug
                    pool.submit(self.behandel, u)
