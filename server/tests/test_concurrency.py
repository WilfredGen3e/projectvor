"""Meerdere vor-mcp-processen (stdio per sessie) delen één brain: slot, index en commits."""

import multiprocessing as mp
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from vor_mcp import card
from vor_mcp.memory import Memory, MemoryFault
from vor_mcp.slot import SlotTimeout, write_lock

REPO = Path(__file__).resolve().parents[2]
FACTS = [
    "De VM-disks van het cluster staan op een NFS-share van een oude pc.",
    "De router draait OpenWrt en staat in de gang naast de meterkast.",
    "Back-ups van de mailserver draaien elke nacht om drie uur via rsync.",
    "Het cluster heeft drie nodes met elk 64 GB werkgeheugen en NVMe-opslag.",
    "Tailscale verbindt de laptop met de LXC zonder poorten open te zetten.",
    "De thermostaat in de woonkamer wordt aangestuurd via Home Assistant op een Pi.",
    "Het wifi-netwerk voor gasten is gescheiden van het thuisnetwerk met een eigen VLAN.",
    "De printer in het kantoor ondersteunt alleen IPP en geen AirPrint op de gastlaag.",
    "Domeinnamen worden beheerd bij een Nederlandse registrar met automatische verlenging.",
    "De zonnepanelen leveren gemiddeld negenduizend kilowattuur per jaar aan het net.",
    "Het rack in de kelder heeft twee UPS-units die samen veertig minuten overbruggen.",
    "Pi-hole filtert de DNS-verzoeken en draait in een aparte container op de tweede node.",
    "De wasmachine heeft een slimme stekker die het verbruik naar de dashboards stuurt.",
    "Voor de camera's op de oprit gebruikt het huis een lokale NVR zonder cloudkoppeling.",
    "De fietsroute naar kantoor is negentien kilometer en duurt bij droog weer zestig minuten.",
    "Het abonnement van de glasvezelverbinding geeft symmetrisch tweeduizend megabit per seconde.",
    "De sleutelkluis in de gang opent met een code die alleen de gezinsleden kennen.",
    "Elke zondagavond controleert een script of alle containers de laatste updates hebben.",
]
CARD = "Anna werkt aan een persoonlijke assistent, houdt van hardlopen op dinsdag en woont met zijn gezin."


@pytest.fixture
def brain(tmp_path):
    path = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", path)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    return path


def _schrijver(brain: str, n: int):
    g = Memory(Path(brain))
    for i in range(n):
        g.remember(FACTS[(int(mp.current_process().name[1:]) * 6 + i) % len(FACTS)], scope="homelab")
    g.close()


def _lezer(brain: str, n: int, out):
    g = Memory(Path(brain))
    try:
        for _ in range(n):
            g.search("server")
        out.put("ok")
    except Exception as e:  # noqa: BLE001
        out.put(repr(e))
    finally:
        g.close()


def _houd_slot_fixed(dir_, fixed, resolve):
    with write_lock(dir_):
        fixed.set()
        resolve.wait(10)


def test_slot_timeout(tmp_path):
    fixed, resolve = threading.Event(), threading.Event()
    t = threading.Thread(target=_houd_slot_fixed, args=(tmp_path / ".vor", fixed, resolve))
    t.start()
    fixed.wait(5)
    with pytest.raises(SlotTimeout):
        with write_lock(tmp_path / ".vor", timeout_s=0.2):
            pass
    resolve.set()
    t.join()
    with write_lock(tmp_path / ".vor", timeout_s=0.2):  # na vrijgeven weer beschikbaar
        pass


def test_bezet_slot_gives_nette_error(brain, monkeypatch):
    g = Memory(brain)
    monkeypatch.setattr("vor_mcp.memory.write-lock", lambda m: write_lock(m, timeout_s=0.1))
    fixed, resolve = threading.Event(), threading.Event()
    t = threading.Thread(target=_houd_slot_fixed, args=(brain / ".vor", fixed, resolve))
    t.start()
    fixed.wait(5)
    with pytest.raises(MemoryFault, match="bezig"):
        g.remember("De NAS heeft vier schijven in RAID 5 en staat in de meterkast.", scope="homelab")
    resolve.set()
    t.join()
    g.close()


def test_card_wait_on_het_slot(brain):
    t0 = time.monotonic()
    with write_lock(brain / ".vor"):
        proces = mp.Process(target=card.write, args=(brain, CARD))
        proces.start()
        time.sleep(0.5)
        assert proces.is_alive()  # wacht op het slot
    proces.join(10)
    assert proces.exitcode == 0 and time.monotonic() - t0 >= 0.5
    assert card.read(brain)[0] == CARD


def test_schrijvers_en_lezers_by_elkaar(brain):
    Memory(brain).close()  # index aanmaken
    out = mp.Queue()
    procs = [mp.Process(target=_schrijver, args=(str(brain), 6), name=f"s{i}") for i in range(3)]
    procs += [mp.Process(target=_lezer, args=(str(brain), 25, out)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    assert all(p.exitcode == 0 for p in procs)
    assert [out.get(timeout=5) for _ in range(2)] == ["ok", "ok"]
    g = Memory(brain)
    assert len(list((brain / "knowledge").glob("K-*.md"))) == 18  # geen verloren of dubbele ID's
    assert g.index.is_current()
    status = subprocess.run(["git", "-C", str(brain), "status", "--porcelain"], capture_output=True, text=True).stdout
    # Alles gecommit, behalve leesregels die lezers na de laatste schrijfactie in het logboek zetten.
    assert [r for r in status.splitlines() if ".vor/log/" not in r] == []
    g.close()
