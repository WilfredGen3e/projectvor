"""Tests voor vor update: controleren, fast-forward, weigeren, terugzetten."""

import json
import subprocess
from pathlib import Path

import pytest

from vor_mcp import update

GIT = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com"]


def git(dir_, *args):
    return subprocess.run([*GIT, "-C", str(dir_), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(dir_, file, content, message):
    path = Path(dir_) / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    git(dir_, "add", "-A")
    git(dir_, "commit", "-q", "-m", message)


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


def nep_install(repo):
    nep_install.calls.append(repo)


nep_install.calls = []


def test_no_update(repos):
    _, lxc = repos
    s = update.check(lxc)
    assert s.behind == 0 and s.error is None
    assert json.loads(update.status_path().read_text())["behind"] == 0


def test_update_beschikbaar_en_bijwerken(repos):
    dev, lxc = repos
    commit(dev, "server/x.py", "print(1)\n", "Fase 2: Telegram")
    commit(dev, "deploy/systemd/vor-agent.service", "[Unit]\n", "Unit aangepast")
    git(dev, "push", "-q", "origin", "main")

    s = update.check(lxc)
    assert s.behind == 2 and s.new == ["Unit aangepast", "Fase 2: Telegram"]
    assert (lxc / "server" / "x.py").exists() is False  # controleren verandert niets

    nep_install.calls.clear()
    r = update.work_update(lxc, install=nep_install)
    assert (lxc / "server" / "x.py").exists()
    assert nep_install.calls == [lxc]
    assert r.titles == ["Unit aangepast", "Fase 2: Telegram"]
    assert not any("systemd" in a for a in r.root_actions)  # de units gaan vanzelf (`vor units`)
    assert "deploy/systemd/vor-agent.service" in r.changed
    assert update.last_status()["behind"] == 0

    t = update.back(lxc, install=nep_install)
    assert t.to_id == r.from_id and not (lxc / "server" / "x.py").exists()


def test_refuses_update_lokale_changes_en_andere_branch(repos):
    dev, lxc = repos
    commit(dev, "a.txt", "1\n", "new")
    git(dev, "push", "-q", "origin", "main")
    (lxc / "README.md").write_text("met de hand aangepast\n")
    with pytest.raises(update.UpdateError, match="lokale wijzigingen"):
        update.work_update(lxc, install=nep_install)
    git(lxc, "checkout", "-q", "README.md")
    git(lxc, "checkout", "-q", "-b", "trial")
    with pytest.raises(update.UpdateError, match="branch"):
        update.work_update(lxc, install=nep_install)


def test_mislukte_installatie_set_back(repos):
    dev, lxc = repos
    before_ = git(lxc, "rev-parse", "HEAD")
    commit(dev, "b.txt", "1\n", "broken")
    git(dev, "push", "-q", "origin", "main")

    def broken(repo):
        raise update.UpdateError("pip install mislukt")

    with pytest.raises(update.UpdateError):
        update.work_update(lxc, install=broken)
    assert git(lxc, "rev-parse", "HEAD") == before_


def test_no_netwerk_gives_nette_error(repos):
    _, lxc = repos
    git(lxc, "remote", "set-url", "origin", "/bestaat/niet")
    s = update.check(lxc)
    assert s.error and "fetch" in s.error
