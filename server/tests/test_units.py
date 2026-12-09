"""Tests voor vor units: alleen afwijkende units, sudo zonder wachtwoord, herstart alleen wat draait."""

from types import SimpleNamespace

from vor_mcp import units


def maak(tmp_path):
    repo, runtime, doel = tmp_path / "repo", tmp_path / "runtime", tmp_path / "etc"
    (repo / "deploy" / "systemd").mkdir(parents=True)
    (runtime / "systemd").mkdir(parents=True)
    doel.mkdir()
    (repo / "deploy" / "systemd" / "vor-brug.service").write_text("brug v2\n")
    (repo / "deploy" / "systemd" / "vor-agent.service").write_text("agent\n")
    (repo / "deploy" / "systemd" / "andere.service").write_text("niet van ons\n")
    (runtime / "systemd" / "vor-slaapfase.timer").write_text("timer\n")
    (doel / "vor-agent.service").write_text("agent\n")  # gelijk
    (doel / "vor-slaapfase.timer").write_text("oude timer\n")  # afwijkend
    return repo, runtime, doel


class NepRun:
    def __init__(self, sudo=True, actief=()):
        self.sudo, self.actief, self.aanroepen = sudo, set(actief), []

    def __call__(self, cmd, **kw):
        self.aanroepen.append(cmd)
        if cmd[:3] == ["sudo", "-n", "true"]:
            return SimpleNamespace(returncode=0 if self.sudo else 1, stdout="", stderr="")
        if cmd[0] == "systemctl" and cmd[1] == "is-active":
            return SimpleNamespace(returncode=0, stdout="active\n" if cmd[2] in self.actief else "inactive\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_alleen_afwijkende_vor_units(tmp_path):
    repo, runtime, doel = maak(tmp_path)
    assert sorted(units.afwijkend(repo, runtime, doel)) == ["vor-brug.service", "vor-slaapfase.timer"]


def test_installeert_en_herstart_alleen_wat_draait(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, doel = maak(tmp_path)
    run = NepRun(actief={"vor-brug.service"})
    res = units.synchroniseer(repo, runtime, doel=doel, run=run)
    assert res.fout is None and res.handmatig == []
    assert res.gewijzigd == ["vor-brug.service", "vor-slaapfase.timer"]
    assert res.herstart == ["vor-brug.service"]
    assert ["sudo", "-n", "systemctl", "daemon-reload"] in run.aanroepen
    assert not any("vor-agent" in " ".join(c) for c in run.aanroepen)
    assert not any("andere" in " ".join(c) for c in run.aanroepen)


def test_zonder_sudo_geeft_commando_en_verandert_niets(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, doel = maak(tmp_path)
    run = NepRun(sudo=False)
    res = units.synchroniseer(repo, runtime, doel=doel, run=run)
    assert res.handmatig and "daemon-reload" in res.handmatig[0]
    assert not any(c[:3] == ["sudo", "-n", "install"] for c in run.aanroepen)


def test_niets_te_doen(tmp_path):
    repo, runtime, doel = maak(tmp_path)
    (doel / "vor-brug.service").write_text("brug v2\n")
    (doel / "vor-slaapfase.timer").write_text("timer\n")
    run = NepRun()
    res = units.synchroniseer(repo, runtime, doel=doel, run=run)
    assert res.gewijzigd == [] and run.aanroepen == []


def test_mislukte_installatie_geeft_fout(tmp_path, monkeypatch):
    monkeypatch.setattr(units.shutil, "which", lambda n: "/usr/bin/sudo")
    repo, runtime, doel = maak(tmp_path)

    def run(cmd, **kw):
        if cmd[:3] == ["sudo", "-n", "install"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="nee")
        return NepRun()(cmd, **kw)

    res = units.synchroniseer(repo, runtime, doel=doel, run=run)
    assert res.fout and "installeren mislukt" in res.fout
