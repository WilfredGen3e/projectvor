"""Tests for vor update: checking, fast-forward, refusing, restoring."""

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
    """A 'GitHub' (bare), a development copy and the installation in the LXC."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    origin, dev, lxc = tmp_path / "origin.git", tmp_path / "dev", tmp_path / "lxc"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(dev)], check=True, capture_output=True)
    git(dev, "checkout", "-q", "-b", "main")
    commit(dev, "README.md", "v1\n", "Eerste versie")
    git(dev, "push", "-q", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(origin), str(lxc)], check=True, capture_output=True)
    return dev, lxc


def fake_install(repo):
    fake_install.calls.append(repo)


fake_install.calls = []


def test_no_update(repos):
    _, lxc = repos
    s = update.check(lxc)
    assert s.behind == 0 and s.error is None
    assert json.loads(update.status_path().read_text())["behind"] == 0


def test_update_available_and_update(repos):
    dev, lxc = repos
    commit(dev, "server/x.py", "print(1)\n", "Fase 2: Telegram")
    commit(dev, "deploy/systemd/vor-agent.service", "[Unit]\n", "Unit aangepast")
    git(dev, "push", "-q", "origin", "main")

    s = update.check(lxc)
    assert s.behind == 2 and s.new == ["Unit aangepast", "Fase 2: Telegram"]
    assert (lxc / "server" / "x.py").exists() is False  # checking changes nothing

    fake_install.calls.clear()
    r = update.work_update(lxc, install=fake_install)
    assert (lxc / "server" / "x.py").exists()
    assert fake_install.calls == [lxc]
    assert r.titles == ["Unit aangepast", "Fase 2: Telegram"]
    assert not any("systemd" in a for a in r.root_actions)  # the units go by themselves (`vor units`)
    assert "deploy/systemd/vor-agent.service" in r.changed
    assert update.last_status()["behind"] == 0

    t = update.back(lxc, install=fake_install)
    assert t.to_id == r.from_id and not (lxc / "server" / "x.py").exists()


def test_refuses_update_local_changes_and_other_branch(repos):
    dev, lxc = repos
    commit(dev, "a.txt", "1\n", "new")
    git(dev, "push", "-q", "origin", "main")
    (lxc / "README.md").write_text("changed by hand\n")
    with pytest.raises(update.UpdateError, match="local changes"):
        update.work_update(lxc, install=fake_install)
    git(lxc, "checkout", "-q", "README.md")
    git(lxc, "checkout", "-q", "-b", "trial")
    with pytest.raises(update.UpdateError, match="branch"):
        update.work_update(lxc, install=fake_install)


def test_failed_installation_set_back(repos):
    dev, lxc = repos
    before_ = git(lxc, "rev-parse", "HEAD")
    commit(dev, "b.txt", "1\n", "broken")
    git(dev, "push", "-q", "origin", "main")

    def broken(repo):
        raise update.UpdateError("pip install mislukt")

    with pytest.raises(update.UpdateError):
        update.work_update(lxc, install=broken)
    assert git(lxc, "rev-parse", "HEAD") == before_


def test_no_network_gives_clean_error(repos):
    _, lxc = repos
    git(lxc, "remote", "set-url", "origin", "/does/not/exist")
    s = update.check(lxc)
    assert s.error and "fetch" in s.error
