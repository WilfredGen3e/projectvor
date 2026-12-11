"""Meerdere vor-mcp-processen (stdio per sessie) delen één brain: slot, index en commits."""

import multiprocessing as mp
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from vor_mcp import kaart
from vor_mcp.geheugen import Geheugen, GeheugenFout
from vor_mcp.slot import SlotTimeout, schrijfslot

REPO = Path(__file__).resolve().parents[2]
FEITEN = [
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
KAART = "Anna werkt aan een persoonlijke assistent, houdt van hardlopen op dinsdag en woont met zijn gezin."


@pytest.fixture
def brain(tmp_path):
    pad = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", pad)
    subprocess.run(["git", "-C", str(pad), "init", "-q"], check=True)
    return pad


def _schrijver(brain: str, n: int):
    g = Geheugen(Path(brain))
    for i in range(n):
        g.onthoud(FEITEN[(int(mp.current_process().name[1:]) * 6 + i) % len(FEITEN)], kader="homelab")
    g.sluit()


def _lezer(brain: str, n: int, uit):
    g = Geheugen(Path(brain))
    try:
        for _ in range(n):
            g.zoek("server")
        uit.put("ok")
    except Exception as e:  # noqa: BLE001
        uit.put(repr(e))
    finally:
        g.sluit()


def _houd_slot_vast(map_, vast, los):
    with schrijfslot(map_):
        vast.set()
        los.wait(10)


def test_slot_timeout(tmp_path):
    vast, los = threading.Event(), threading.Event()
    t = threading.Thread(target=_houd_slot_vast, args=(tmp_path / ".vor", vast, los))
    t.start()
    vast.wait(5)
    with pytest.raises(SlotTimeout):
        with schrijfslot(tmp_path / ".vor", timeout_s=0.2):
            pass
    los.set()
    t.join()
    with schrijfslot(tmp_path / ".vor", timeout_s=0.2):  # na vrijgeven weer beschikbaar
        pass


def test_bezet_slot_geeft_nette_fout(brain, monkeypatch):
    g = Geheugen(brain)
    monkeypatch.setattr("vor_mcp.geheugen.schrijfslot", lambda m: schrijfslot(m, timeout_s=0.1))
    vast, los = threading.Event(), threading.Event()
    t = threading.Thread(target=_houd_slot_vast, args=(brain / ".vor", vast, los))
    t.start()
    vast.wait(5)
    with pytest.raises(GeheugenFout, match="bezig"):
        g.onthoud("De NAS heeft vier schijven in RAID 5 en staat in de meterkast.", kader="homelab")
    los.set()
    t.join()
    g.sluit()


def test_kaart_wacht_op_het_slot(brain):
    t0 = time.monotonic()
    with schrijfslot(brain / ".vor"):
        proces = mp.Process(target=kaart.schrijf, args=(brain, KAART))
        proces.start()
        time.sleep(0.5)
        assert proces.is_alive()  # wacht op het slot
    proces.join(10)
    assert proces.exitcode == 0 and time.monotonic() - t0 >= 0.5
    assert kaart.lees(brain)[0] == KAART


def test_schrijvers_en_lezers_door_elkaar(brain):
    Geheugen(brain).sluit()  # index aanmaken
    uit = mp.Queue()
    procs = [mp.Process(target=_schrijver, args=(str(brain), 6), name=f"s{i}") for i in range(3)]
    procs += [mp.Process(target=_lezer, args=(str(brain), 25, uit)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    assert all(p.exitcode == 0 for p in procs)
    assert [uit.get(timeout=5) for _ in range(2)] == ["ok", "ok"]
    g = Geheugen(brain)
    assert len(list((brain / "kennis").glob("K-*.md"))) == 18  # geen verloren of dubbele ID's
    assert g.index.is_actueel()
    status = subprocess.run(["git", "-C", str(brain), "status", "--porcelain"], capture_output=True, text=True).stdout
    # Alles gecommit, behalve leesregels die lezers na de laatste schrijfactie in het logboek zetten.
    assert [r for r in status.splitlines() if ".vor/log/" not in r] == []
    g.sluit()
