"""Tests voor vor update: controleren, fast-forward, weigeren, terugzetten."""

import json
import subprocess
from pathlib import Path

import pytest

from vor_mcp import update

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com"]


def git(map_, *args):
    return subprocess.run([*GIT, "-C", str(map_), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(map_, bestand, inhoud, bericht):
    pad = Path(map_) / bestand
    pad.parent.mkdir(parents=True, exist_ok=True)
    pad.write_text(inhoud)
    git(map_, "add", "-A")
    git(map_, "commit", "-q", "-m", bericht)


@pytest.fixture
def repos(tmp_path, monkeypatch):
    """Een 'GitHub' (bare), een ontwikkelkopie en de installatie in de LXC."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    origin, dev, lxc = tmp_path / "origin.git", tmp_path / "dev", tmp_path / "lxc"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(dev)], check=True, capture_output=True)
    git(dev, "checkout", "-q", "-b", "main")
    commit(dev, "README.md", "v1\n", "Eerste versie")
    git(dev, "push", "-q", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(origin), str(lxc)], check=True, capture_output=True)
    return dev, lxc


def nep_installeer(repo):
    nep_installeer.aanroepen.append(repo)


nep_installeer.aanroepen = []


def test_geen_update(repos):
    _, lxc = repos
    s = update.controleer(lxc)
    assert s.achter == 0 and s.fout is None
    assert json.loads(update.status_pad().read_text())["achter"] == 0


def test_update_beschikbaar_en_bijwerken(repos):
    dev, lxc = repos
    commit(dev, "server/x.py", "print(1)\n", "Fase 2: Telegram")
    commit(dev, "deploy/systemd/vor-agent.service", "[Unit]\n", "Unit aangepast")
    git(dev, "push", "-q", "origin", "main")

    s = update.controleer(lxc)
    assert s.achter == 2 and s.nieuw == ["Unit aangepast", "Fase 2: Telegram"]
    assert (lxc / "server" / "x.py").exists() is False  # controleren verandert niets

    nep_installeer.aanroepen.clear()
    r = update.werk_bij(lxc, installeer=nep_installeer)
    assert (lxc / "server" / "x.py").exists()
    assert nep_installeer.aanroepen == [lxc]
    assert r.titels == ["Unit aangepast", "Fase 2: Telegram"]
    assert not any("systemd" in a for a in r.root_acties)  # de units gaan vanzelf (`vor units`)
    assert "deploy/systemd/vor-agent.service" in r.gewijzigd
    assert update.laatste_status()["achter"] == 0

    t = update.terug(lxc, installeer=nep_installeer)
    assert t.naar == r.van and not (lxc / "server" / "x.py").exists()


def test_weigert_bij_lokale_wijzigingen_en_andere_tak(repos):
    dev, lxc = repos
    commit(dev, "a.txt", "1\n", "nieuw")
    git(dev, "push", "-q", "origin", "main")
    (lxc / "README.md").write_text("met de hand aangepast\n")
    with pytest.raises(update.UpdateFout, match="lokale wijzigingen"):
        update.werk_bij(lxc, installeer=nep_installeer)
    git(lxc, "checkout", "-q", "README.md")
    git(lxc, "checkout", "-q", "-b", "proef")
    with pytest.raises(update.UpdateFout, match="tak"):
        update.werk_bij(lxc, installeer=nep_installeer)


def test_mislukte_installatie_zet_terug(repos):
    dev, lxc = repos
    voor = git(lxc, "rev-parse", "HEAD")
    commit(dev, "b.txt", "1\n", "kapot")
    git(dev, "push", "-q", "origin", "main")

    def kapot(repo):
        raise update.UpdateFout("pip install mislukt")

    with pytest.raises(update.UpdateFout):
        update.werk_bij(lxc, installeer=kapot)
    assert git(lxc, "rev-parse", "HEAD") == voor


def test_geen_netwerk_geeft_nette_fout(repos):
    _, lxc = repos
    git(lxc, "remote", "set-url", "origin", "/bestaat/niet")
    s = update.controleer(lxc)
    assert s.fout and "fetch" in s.fout
