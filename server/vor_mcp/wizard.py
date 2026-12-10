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
from . import instellingen

OVER = """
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


class Afgebroken(Exception):
    pass


class Vrager:
    """Alle interactie op één plek, zodat de wizard te testen is."""

    def __init__(
        self,
        invoer: Callable[[str], str] = input,
        geheim: Callable[[str], str] = getpass.getpass,
        uit: Callable[[str], None] = print,
    ):
        self._invoer, self._geheim, self.zeg = invoer, geheim, uit

    def _lees(self, prompt: str) -> str:
        try:
            return self._invoer(prompt).strip()
        except EOFError as e:
            raise Afgebroken from e

    def tekst(self, vraag: str, standaard: str = "", *, verplicht: bool = False) -> str:
        while True:
            hint = f" [{standaard}]" if standaard else ""
            antwoord = self._lees(f"{vraag}{hint}: ") or standaard
            if antwoord or not verplicht:
                return antwoord
            self.zeg("  Dit veld is verplicht.")

    def jn(self, vraag: str, standaard: bool) -> bool:
        while True:
            antwoord = self._lees(f"{vraag} [{'J/n' if standaard else 'j/N'}]: ").lower()
            if not antwoord:
                return standaard
            if antwoord in ("j", "ja", "y", "yes"):
                return True
            if antwoord in ("n", "nee", "no"):
                return False
            self.zeg("  Antwoord met j of n.")

    def keuze(self, vraag: str, opties: list[str], standaard: str) -> str:
        self.zeg(vraag)
        for i, optie in enumerate(opties, 1):
            self.zeg(f"  {i}. {optie}{'  (huidig)' if optie == standaard else ''}")
        while True:
            antwoord = self._lees(f"Keuze [{opties.index(standaard) + 1 if standaard in opties else 1}]: ")
            if not antwoord:
                return standaard if standaard in opties else opties[0]
            if antwoord.isdigit() and 1 <= int(antwoord) <= len(opties):
                return opties[int(antwoord) - 1]
            self.zeg(f"  Kies 1 t/m {len(opties)}.")

    def geheim(self, vraag: str, aanwezig: bool) -> str | None:
        """Onzichtbare invoer. Leeg = bestaande waarde houden (None)."""
        hint = " (leeg laten = huidige houden)" if aanwezig else ""
        try:
            antwoord = self._geheim(f"{vraag}{hint}: ").strip()
        except EOFError as e:
            raise Afgebroken from e
        return antwoord or None

    def tijd(self, vraag: str, standaard: str) -> str:
        while True:
            antwoord = self.tekst(vraag, standaard)
            if re.match(r"^([01]\d|2[0-3]):[0-5]\d$", antwoord):
                return antwoord
            self.zeg("  Gebruik UU:MM, bijvoorbeeld 07:00.")


# ---------------------------------------------------------------- Claude


def stap_claude(v: Vrager) -> bool:
    """Controleer of Claude Code werkt met het abonnement. Geeft True als het werkt."""
    v.zeg("\n1. Claude")
    claude = check_mod.claude_pad()
    if not claude:
        v.zeg("  Claude Code is niet gevonden. Installeer het als deze gebruiker:")
        v.zeg("    npm install --prefix ~/.local -g @anthropic-ai/claude-code")
        return False
    v.zeg("  Testvraag sturen (kan een halve minuut duren)…")
    gelukt, melding = check_mod.test_claude_login(claude)
    if gelukt:
        v.zeg("  ✓ Claude werkt.")
        return True
    v.zeg(f"  ✗ Claude antwoordt niet: {melding}")
    if v.jn("  Nu inloggen met je abonnement? (Claude start; log in en sluit af met /exit)", True):
        subprocess.run([claude])
        gelukt, melding = check_mod.test_claude_login(claude)
        v.zeg("  ✓ Claude werkt." if gelukt else f"  ✗ Nog steeds niet: {melding}")
    return gelukt


# ---------------------------------------------------------------- vragen


def vragen(v: Vrager, huidig: dict, *, uitgebreid: bool) -> dict:
    inst = copy.deepcopy(huidig)
    v.zeg("\n2. Over jou")
    inst["naam"] = v.tekst("  Hoe mag Vör je noemen?", huidig["naam"], verplicht=True)
    inst["taal"] = v.tekst("  In welke taal praat Vör met je?", huidig["taal"], verplicht=True)
    while True:
        inst["tijdzone"] = v.tekst("  Tijdzone (voor de slaapfase en meldingen)", huidig["tijdzone"], verplicht=True)
        if not any(f.startswith("tijdzone") for f in instellingen.controleer(inst)):
            break
        v.zeg("  Die tijdzone ken ik niet; probeer bijv. Europe/Amsterdam.")

    if uitgebreid:
        inst["eenheden"] = v.tekst("  Eenheden en notatie", huidig["eenheden"], verplicht=True)
        inst["over_gebruiker"] = v.tekst(
            "  Eén zin over jezelf, zodat Vör het juiste niveau kiest (optioneel)", huidig["over_gebruiker"]
        )
        v.zeg("\n3. Persoonlijkheid")
        inst["toon"] = v.keuze("  Toon:", instellingen.TOON_OPTIES, huidig["toon"])
        inst["tegenspraak"] = v.keuze(
            "  Wanneer mag Vör je tegenspreken?", instellingen.TEGENSPRAAK_OPTIES, huidig["tegenspraak"]
        )
        w = huidig["werkwijze"]
        inst["werkwijze"] = {
            "stap_voor_stap": v.jn("  Uitleg stap voor stap (één stap, dan wachten op \"gedaan\")?", w["stap_voor_stap"]),
            "eerlijk_over_onzekerheid": v.jn("  Eerlijk zeggen als hij iets niet zeker weet?", w["eerlijk_over_onzekerheid"]),
            "verbanden_leggen": v.jn("  Uit zichzelf verbanden leggen met eerdere gesprekken?", w["verbanden_leggen"]),
            "avond_formaat": v.jn("  Grote dingen opknippen in stukken van één avond?", w["avond_formaat"]),
        }
        v.zeg("\n4. Geheugen")
        while True:
            tekst = v.tekst("  Kaders (onderwerpsgebieden), gescheiden door komma's", ", ".join(huidig["kaders"]))
            kaders = [k.strip().lower().replace(" ", "_") for k in tekst.split(",") if k.strip()]
            fout = [k for k in kaders if not re.match(r"^[a-z][a-z0-9_]{0,39}$", k)]
            if kaders and not fout:
                inst["kaders"] = kaders
                break
            v.zeg("  Gebruik korte namen met letters, cijfers en _, bijvoorbeeld: gezin, homelab")
        inst["profielen"] = vraag_profielen(v, inst)

    v.zeg("\n5. Telegram" if uitgebreid else "\n3. Telegram")
    pro = copy.deepcopy(huidig["proactief"])
    pro["telegram"] = v.jn("  Wil je Vör via Telegram berichten laten sturen?", pro["telegram"])
    if uitgebreid and pro["telegram"]:
        pro["briefing"] = v.tijd("  Tijd van de ochtendbriefing", pro["briefing"])
        pro["stilte"] = [v.tijd("  Stilte vanaf", pro["stilte"][0]), v.tijd("  Stilte tot", pro["stilte"][1])]
        while True:
            m = v.tekst("  Maximaal aantal berichten per dag", str(pro["max_berichten_per_dag"]))
            if m.isdigit() and 0 <= int(m) <= 20:
                pro["max_berichten_per_dag"] = int(m)
                break
            v.zeg("  Kies 0 t/m 20.")
    inst["proactief"] = pro

    if uitgebreid:
        v.zeg("\n6. Paden")
        for sleutel, vraag in (("brain", "Geheugen (brain)"), ("runtime", "Werkmap van Vör"), ("env", "Geheimen")):
            while True:
                pad = v.tekst(f"  {vraag}", huidig["paden"][sleutel])
                if pad.startswith("/"):
                    inst["paden"][sleutel] = pad
                    break
                v.zeg("  Gebruik een absoluut pad.")
    return inst


def vraag_profielen(v: Vrager, inst: dict) -> dict:
    """Extra profielen naast jezelf, bijvoorbeeld voor het gezin. Elk ziet alleen de kaders die je kiest."""
    profielen = copy.deepcopy(inst.get("profielen") or {})
    if profielen:
        v.zeg("  Bestaande profielen: " + ", ".join(f"{k} ({', '.join(p['kaders'])})" for k, p in profielen.items()))
    while v.jn("  Wil je een extra profiel toevoegen (bijvoorbeeld voor het gezin)? Dat ziet alleen de kaders die je kiest",
               False):
        while True:
            sleutel = v.tekst("  Korte naam van het profiel (bijv. gezin)", "").strip().lower()
            if not re.match(r"^[a-z][a-z0-9_]{0,29}$", sleutel) or sleutel == "ik":
                v.zeg("  Gebruik een korte naam met kleine letters, cijfers en _ (niet 'ik').")
            elif sleutel in profielen:
                v.zeg("  Die naam bestaat al.")
            else:
                break
        naam = v.tekst("  Hoe spreekt Vör dit profiel aan?", sleutel.capitalize(), verplicht=True)
        while True:
            tekst = v.tekst(f"  Welke kaders mag dit profiel zien? Kies uit: {', '.join(inst['kaders'])}", "")
            gekozen = [k.strip() for k in tekst.split(",") if k.strip()]
            if gekozen and all(k in inst["kaders"] for k in gekozen):
                break
            v.zeg("  Kies minstens één kader uit de lijst.")
        profielen[sleutel] = {"naam": naam, "kaders": gekozen}
        v.zeg("  Een chat koppel je daarna met `vor profiel koppel` (komt in de volgende stap).")
    return profielen


def vraag_geheimen(v: Vrager, inst: dict, bestaand: dict[str, str]) -> dict[str, str]:
    if not inst["proactief"]["telegram"]:
        return {}
    v.zeg("  Maak een bot via @BotFather in Telegram en kopieer het token. Je chat-ID krijg je via @userinfobot.")
    uit: dict[str, str] = {}
    for sleutel, vraag in (("TELEGRAM_BOT_TOKEN", "  Bot-token"), ("TELEGRAM_CHAT_ID", "  Chat-ID")):
        waarde = v.geheim(vraag, bool(bestaand.get(sleutel)))
        if waarde:
            uit[sleutel] = waarde
    return uit


def samenvatting(inst: dict) -> list[str]:
    pro = inst["proactief"]
    regels = [
        f"  Naam:        {inst['naam']}",
        f"  Taal:        {inst['taal']}",
        f"  Tijdzone:    {inst['tijdzone']}",
        f"  Toon:        {inst['toon']} (tegenspraak: {inst['tegenspraak']})",
        f"  Kaders:      {', '.join(inst['kaders'])}",
        *([f"  Profielen:   " + "; ".join(f"{k} ({', '.join(p['kaders'])})" for k, p in inst["profielen"].items())]
          if inst["profielen"] else []),
        f"  Telegram:    {'aan' if pro['telegram'] else 'uit'}",
    ]
    if pro["telegram"]:
        regels.append(
            f"  Briefing:    {pro['briefing']}, stilte {pro['stilte'][0]}–{pro['stilte'][1]},"
            f" max. {pro['max_berichten_per_dag']} per dag"
        )
    regels += [
        f"  Brain:       {inst['paden']['brain']}",
        f"  Werkmap:     {inst['paden']['runtime']}",
        f"  Geheimen:    {inst['paden']['env']}",
    ]
    return regels


# ---------------------------------------------------------------- schrijven


def schrijf_geheimen(pad: Path, nieuw: dict[str, str]) -> None:
    """Voeg geheimen samen met het bestaande bestand; rechten 600. Waarden worden nooit afgedrukt."""
    if not nieuw and pad.exists():
        return
    regels: list[str] = []
    gezien: set[str] = set()
    if pad.exists():
        for regel in pad.read_text(encoding="utf-8").splitlines():
            sleutel = regel.split("=", 1)[0].strip() if "=" in regel and not regel.lstrip().startswith("#") else None
            if sleutel in nieuw:
                regels.append(f"{sleutel}={nieuw[sleutel]}")
                gezien.add(sleutel)
            else:
                regels.append(regel)
    else:
        regels.append("# Geheimen van Vör. Rechten 600, nooit in git. Beheerd door `vor setup`.")
    for sleutel, waarde in nieuw.items():
        if sleutel not in gezien:
            regels.append(f"{sleutel}={waarde}")
    pad.parent.mkdir(parents=True, exist_ok=True)
    oud_umask = os.umask(0o077)
    try:
        tijdelijk = pad.with_name(pad.name + ".tmp")
        tijdelijk.write_text("\n".join(regels) + "\n", encoding="utf-8")
        tijdelijk.chmod(0o600)
        os.replace(tijdelijk, pad)
    finally:
        os.umask(oud_umask)


def maak_brain(brain: Path, repo: Path) -> bool:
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


def _back_up(pad: Path) -> Path:
    doel = pad.with_name(f"{pad.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(pad, doel)
    return doel


def afronden(v: Vrager, inst: dict, config_pad: Path, geheimen: dict[str, str], repo: Path) -> int:
    instellingen.opslaan(inst, config_pad)
    v.zeg(f"  ✓ {config_pad} opgeslagen")

    env = Path(inst["paden"]["env"])
    if geheimen or (inst["proactief"]["telegram"] and not env.exists()):
        try:
            schrijf_geheimen(env, geheimen)
            v.zeg(f"  ✓ geheimen opgeslagen in {env} (rechten 600)")
        except PermissionError:
            v.zeg(f"  ✗ geen schrijfrechten op {env}. Vraag een beheerder:")
            v.zeg(f"      sudo install -o $USER -m 600 /dev/null {env}  en draai `vor setup` opnieuw")

    brain = Path(inst["paden"]["brain"])
    try:
        if maak_brain(brain, repo):
            v.zeg(f"  ✓ lege brain gemaakt in {brain}")
    except (PermissionError, ValueError, subprocess.CalledProcessError) as e:
        v.zeg(f"  ✗ brain niet gemaakt: {e}")

    v.zeg("\nBestanden genereren (vor apply):")
    try:
        res = apply_mod.voer_uit(apply_mod.maak_plan(inst, repo))
        apply_mod.toon(res)
    except (ValueError, PermissionError) as e:
        v.zeg(f"  ✗ {e}")
        return 1

    v.zeg("\nControle (vor check):")
    code = check_mod.toon(check_mod.controles(config_pad, repo=repo))

    runtime = inst["paden"]["runtime"]
    v.zeg("\nVolgende stap:")
    v.zeg(f"  Eén keer:     cd {runtime} && claude")
    v.zeg("                log in, vertrouw de map en keur de MCP-server 'vor' goed; daarna /exit")
    v.zeg("  Diensten:     vor units   (installeert de systemd-units en zet de timers aan)")
    if inst["proactief"]["telegram"]:
        v.zeg("  Telegram:     sudo systemctl enable --now vor-brug.service")
    return code


# ---------------------------------------------------------------- hoofdroutines


def interactief(config_pad: Path, *, repo: Path | None = None, zonder_claude: bool = False, v: Vrager | None = None) -> int:
    v = v or Vrager()
    repo = repo or apply_mod.repo_map()
    try:
        v.zeg(OVER)
        if not zonder_claude and not stap_claude(v):
            if not v.jn("  Toch verdergaan met instellen?", True):
                return 1

        huidig = instellingen.aanvullen({})
        if config_pad.exists():
            try:
                huidig = instellingen.laad(config_pad)
                ongeldig = False
            except instellingen.OngeldigeInstellingen as e:
                ongeldig = True
                v.zeg(f"\n{config_pad} bevat fouten: {'; '.join(e.fouten)}")
            opties = ["nalopen en bijwerken", "opnieuw beginnen (met back-up)"]
            if not ongeldig:
                opties.insert(0, "behouden (alleen apply en check)")
            keuze = v.keuze(f"\nEr is al een installatie ({config_pad}). Wat wil je?", opties, opties[0])
            if keuze.startswith("behouden"):
                return afronden(v, huidig, config_pad, {}, repo)
            if keuze.startswith("opnieuw"):
                v.zeg(f"  Back-up: {_back_up(config_pad)}")
                huidig = instellingen.aanvullen({})
            elif ongeldig:
                huidig = instellingen.aanvullen({})

        uitgebreid = v.keuze(
            "\nHoe wil je instellen?",
            ["snel (naam, taal, Telegram; de rest standaard)", "uitgebreid (alles langslopen)"],
            "snel (naam, taal, Telegram; de rest standaard)",
        ).startswith("uitgebreid")
        inst = vragen(v, huidig, uitgebreid=uitgebreid)
        geheimen = vraag_geheimen(v, inst, check_mod.env_lezen(Path(inst["paden"]["env"])))

        v.zeg("\nSamenvatting:")
        for regel in samenvatting(inst):
            v.zeg(regel)
        if not v.jn("\nOpslaan en toepassen?", True):
            v.zeg("Niets opgeslagen.")
            return 1
        return afronden(v, inst, config_pad, geheimen, repo)
    except (Afgebroken, KeyboardInterrupt):
        v.zeg("\nAfgebroken; niets opgeslagen.")
        return 130


def niet_interactief(
    config_pad: Path,
    waarden: dict,
    *,
    repo: Path | None = None,
    test_claude: bool = False,
    v: Vrager | None = None,
) -> int:
    """Voor scripts. Waarden vullen de bestaande vor.yaml (of de standaarden) aan.

    Geheimen komen uit de omgevingsvariabelen TELEGRAM_BOT_TOKEN en TELEGRAM_CHAT_ID.
    """
    v = v or Vrager()
    repo = repo or apply_mod.repo_map()
    if test_claude:
        claude = check_mod.claude_pad()
        if not claude or not check_mod.test_claude_login(claude)[0]:
            v.zeg("✗ Claude werkt niet; start `claude` als deze gebruiker en log in.")
            return 1
    basis = instellingen.laad(config_pad) if config_pad.exists() else instellingen.aanvullen({})
    inst = instellingen._samenvoegen(basis, waarden)
    fouten = instellingen.controleer(inst)
    if fouten:
        for f in fouten:
            v.zeg(f"✗ {f}")
        return 2
    geheimen = {k: os.environ[k] for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID") if os.environ.get(k)}
    return afronden(v, inst, config_pad, geheimen, repo)
