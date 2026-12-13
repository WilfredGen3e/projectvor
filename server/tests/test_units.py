"""Tests for vor units: only deviating units, passwordless sudo, restart only what runs."""

from pathlib import Path
from types import SimpleNamespace

from vor_mcp import units


def create(tmp_path):
    repo, runtime, target = tmp_path / "repo", tmp_path / "runtime", tmp_path / "etc"
    (repo / "deploy" / "systemd").mkdir(parents=True)
    (runtime / "systemd").mkdir(parents=True)
    target.mkdir()
    (repo / "deploy" / "systemd" / "vor-bridge.service").write_text("bridge v2\n")
    (repo / "deploy" / "systemd" / "vor-agent.service").write_text("agent\n")
    (repo / "deploy" / "systemd" / "andere.service").write_text("not ours\n")
    (runtime / "systemd" / "vor-sleep-phase.timer").write_text("timer\n")
    (target / "vor-agent.service").write_text("agent\n")  # gelijk
    (target / "vor-sleep-phase.timer").write_text("old timer\n")  # deviating
    return repo, runtime, target


class FakeRun:
    def __init__(self, sudo=True, active=()):
        self.sudo, self.active, self.calls = sudo, set(active), []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[:3] == ["sudo", "-n", "true"]:
            return SimpleNamespace(returncode=0 if self.sudo else 1, stdout="", stderr="")
        if cmd[0] == "systemctl" and cmd[1] == "is-active":
            return SimpleNamespace(returncode=0, stdout="active\n" if cmd[2] in self.active else "inactive\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_only_deviating_vor_units(tmp_path):
    repo, runtime, target = create(tmp_path)
    assert sorted(units.deviating(repo, runtime, target)) == ["vor-bridge.service", "vor-sleep-phase.timer"]


def test_installs_and_restart_only_what_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create(tmp_path)
    run = FakeRun(active={"vor-bridge.service"})
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.error is None and res.manual == []
    assert res.changed == ["vor-bridge.service", "vor-sleep-phase.timer"]
    assert res.restart == ["vor-bridge.service"]
    assert ["sudo", "-n", "systemctl", "daemon-reload"] in run.calls
    assert not any("vor-agent" in " ".join(c) for c in run.calls)
    assert not any("andere" in " ".join(c) for c in run.calls)


def test_without_sudo_gives_commando_and_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create(tmp_path)
    run = FakeRun(sudo=False)
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.manual and "daemon-reload" in res.manual[0]
    assert not any(c[:3] == ["sudo", "-n", "install"] for c in run.calls)


def test_nothing_too_do(tmp_path):
    repo, runtime, target = create(tmp_path)
    (target / "vor-bridge.service").write_text("bridge v2\n")
    (target / "vor-sleep-phase.timer").write_text("timer\n")
    run = FakeRun()
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.changed == [] and run.calls == []


def test_failed_installation_gives_error(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create(tmp_path)

    def run(cmd, **kw):
        if cmd[:3] == ["sudo", "-n", "install"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="no")
        return FakeRun()(cmd, **kw)

    res = units.sync(repo, runtime, target=target, run=run)
    assert res.error and "failed" in res.error


def create_timer(tmp_path):
    repo, runtime, target = tmp_path / "repo", tmp_path / "runtime", tmp_path / "etc"
    (repo / "deploy" / "systemd").mkdir(parents=True)
    (runtime / "systemd").mkdir(parents=True)
    target.mkdir()
    (repo / "deploy" / "systemd" / "vor-watch.timer").write_text("[Timer]\nOnBootSec=5min\n")
    (repo / "deploy" / "systemd" / "vor-watch.service").write_text("[Service]\nExecStart=vor waak\n")
    return repo, runtime, target


def test_new_timer_goes_on_and_a_existing_becomes_only_updated(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create_timer(tmp_path)
    run = FakeRun()
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.enabled == ["vor-watch.timer"]
    assert ["sudo", "-n", "systemctl", "enable", "--now", "vor-watch.timer"] in run.calls

    (target / "vor-watch.timer").write_text("old\n")  # existed already: update, do not switch on again
    run = FakeRun()
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.enabled == [] and not any(c[:4] == ["sudo", "-n", "systemctl", "enable"] for c in run.calls)


def test_bridge_becomes_after_a_update_restart_but_only_if_it_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create(tmp_path)
    for n in ("vor-bridge.service", "vor-agent.service"):
        (target / n).write_text((repo / "deploy" / "systemd" / n).read_text())
    (target / "vor-sleep-phase.timer").write_text("timer\n")
    run = FakeRun(active={"vor-bridge.service"})
    res = units.sync(repo, runtime, target=target, run=run, restart_bridge=True)
    assert res.restart == ["vor-bridge.service"] and res.changed == []
    assert ["sudo", "-n", "systemctl", "try-restart", "vor-bridge.service"] in run.calls
    run = FakeRun(active=set())
    assert units.sync(repo, runtime, target=target, run=run, restart_bridge=True).restart == []
    run = FakeRun(active={"vor-bridge.service"})
    assert units.sync(repo, runtime, target=target, run=run).restart == []  # without the wish: not


def test_units_with_a_dutch_name_are_retired_and_the_bridge_keeps_running(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, target = create(tmp_path)
    (target / "vor-brug.service").write_text("old bridge\n")
    (target / "vor-slaapfase.timer").write_text("old timer\n")
    run = FakeRun(active={"vor-brug.service"})
    res = units.sync(repo, runtime, target=target, run=run)
    assert res.retired == ["vor-brug.service", "vor-slaapfase.timer"]
    assert ["sudo", "-n", "systemctl", "disable", "--now", "vor-brug.service"] in run.calls
    assert ["sudo", "-n", "rm", "-f", str(target / "vor-brug.service")] in run.calls
    assert ["sudo", "-n", "systemctl", "enable", "--now", "vor-bridge.service"] in run.calls   # it was running
    assert run.calls.index(["sudo", "-n", "systemctl", "disable", "--now", "vor-brug.service"]) < run.calls.index(
        ["sudo", "-n", "systemctl", "enable", "--now", "vor-bridge.service"])


def test_every_service_has_vor_on_its_path():
    """The agents call `vor` through Bash; systemd's default path does not have ~/.local/bin."""
    services = sorted((Path(__file__).resolve().parents[2] / "deploy" / "systemd").glob("vor-*.service"))
    assert services
    without = [s.name for s in services if "Environment=PATH=/home/vor/.local/bin:" not in s.read_text(encoding="utf-8")]
    assert not without, without
