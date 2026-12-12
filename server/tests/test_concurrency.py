"""Several vor-mcp processes (stdio per session) share one brain: lock, index and commits."""

import multiprocessing as mp
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from vor_mcp import card
from vor_mcp.memory import Memory, MemoryFault
from vor_mcp.lock import LockTimeout, write_lock

REPO = Path(__file__).resolve().parents[2]
FACTS = [
    "The VM disks of the cluster are on an NFS share on an old PC.",
    "The router runs OpenWrt and sits in the hallway next to the meter cupboard.",
    "Mail server backups run every night at three o'clock via rsync.",
    "The cluster has three nodes with 64 GB of memory each and NVMe storage.",
    "Tailscale connects the laptop to the LXC without opening any ports.",
    "The thermostat in the living room is controlled via Home Assistant on a Pi.",
    "The guest wifi network is separated from the home network with its own VLAN.",
    "The printer in the office only supports IPP and no AirPrint on the guest layer.",
    "Domain names are managed at a Dutch registrar with automatic renewal.",
    "The solar panels deliver on average nine thousand kilowatt hours per year to the grid.",
    "The rack in the basement has two UPS units that together bridge forty minutes.",
    "Pi-hole filters the DNS requests and runs in a separate container on the second node.",
    "The washing machine has a smart plug that sends the consumption to the dashboards.",
    "For the cameras on the driveway the house uses a local NVR without a cloud connection.",
    "The bike route to the office is nineteen kilometres and takes sixty minutes in dry weather.",
    "The fibre subscription gives a symmetric two thousand megabit per second.",
    "The key safe in the hallway opens with a code that only the family members know.",
    "Every Sunday evening a script checks whether all containers have the latest updates.",
]
CARD = "Anna works on a personal assistant, likes running on Tuesdays and lives with their family."


@pytest.fixture
def brain(tmp_path):
    path = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", path)
    subprocess.run(["git", "-C", str(path), "init", "-q"], check=True)
    return path


def _writer(brain: str, n: int):
    g = Memory(Path(brain))
    for i in range(n):
        g.remember(FACTS[(int(mp.current_process().name[1:]) * 6 + i) % len(FACTS)], scope="homelab")
    g.close()


def _reader(brain: str, n: int, out):
    g = Memory(Path(brain))
    try:
        for _ in range(n):
            g.search("server")
        out.put("ok")
    except Exception as e:  # noqa: BLE001
        out.put(repr(e))
    finally:
        g.close()


def _keep_slot_fixed(dir_, fixed, resolve):
    with write_lock(dir_):
        fixed.set()
        resolve.wait(10)


def test_slot_timeout(tmp_path):
    fixed, resolve = threading.Event(), threading.Event()
    t = threading.Thread(target=_keep_slot_fixed, args=(tmp_path / ".vor", fixed, resolve))
    t.start()
    fixed.wait(5)
    with pytest.raises(LockTimeout):
        with write_lock(tmp_path / ".vor", timeout_s=0.2):
            pass
    resolve.set()
    t.join()
    with write_lock(tmp_path / ".vor", timeout_s=0.2):  # na vrijgeven weer beschikbaar
        pass


def test_busy_slot_gives_clean_error(brain, monkeypatch):
    g = Memory(brain)
    monkeypatch.setattr("vor_mcp.memory.write_lock", lambda m: write_lock(m, timeout_s=0.1))
    fixed, resolve = threading.Event(), threading.Event()
    t = threading.Thread(target=_keep_slot_fixed, args=(brain / ".vor", fixed, resolve))
    t.start()
    fixed.wait(5)
    with pytest.raises(MemoryFault, match="busy"):
        g.remember("The NAS has four disks in RAID 5 and sits in the meter cupboard.", scope="homelab")
    resolve.set()
    t.join()
    g.close()


def test_card_waits_for_the_lock(brain):
    t0 = time.monotonic()
    with write_lock(brain / ".vor"):
        proces = mp.Process(target=card.write, args=(brain, CARD))
        proces.start()
        time.sleep(0.5)
        assert proces.is_alive()  # waits for the lock
    proces.join(10)
    assert proces.exitcode == 0 and time.monotonic() - t0 >= 0.5
    assert card.read(brain)[0] == CARD


def test_writers_and_readers_by_each_other(brain):
    Memory(brain).close()  # index aanmaken
    out = mp.Queue()
    procs = [mp.Process(target=_writer, args=(str(brain), 6), name=f"s{i}") for i in range(3)]
    procs += [mp.Process(target=_reader, args=(str(brain), 25, out)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    assert all(p.exitcode == 0 for p in procs)
    assert [out.get(timeout=5) for _ in range(2)] == ["ok", "ok"]
    g = Memory(brain)
    assert len(list((brain / "knowledge").glob("K-*.md"))) == 18  # no lost or duplicate IDs
    assert g.index.is_current()
    status = subprocess.run(["git", "-C", str(brain), "status", "--porcelain"], capture_output=True, text=True).stdout
    # Everything committed, except read lines that readers put in the log after the last write action.
    assert [r for r in status.splitlines() if ".vor/log/" not in r] == []
    g.close()
