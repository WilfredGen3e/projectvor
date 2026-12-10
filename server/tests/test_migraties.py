"""Migraties: eerst een back-up, één keer, nooit half opslaan, en terug te draaien."""

import shutil
from pathlib import Path

import pytest
import yaml

from vor_mcp import instellingen, migraties
from vor_mcp.migraties import Migratie, MigratieFout

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def opzet(tmp_path, monkeypatch):
    monkeypatch.setattr(migraties.update, "staat_map", lambda: tmp_path / "lokaal")
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    config = tmp_path / "vor.yaml"
    config.write_text(yaml.safe_dump({"naam": "Anna", "paden": {"brain": str(brain), "staat": str(tmp_path / "staat")}}))
    return config, brain, tmp_path


def _hernoem(ruw):
    return {**ruw, "toon": "Kort"}


def _merk(brain):
    (brain / "gemigreerd.txt").write_text("ja")


STAPPEN = [Migratie(2, "toon omgezet", yaml=_hernoem), Migratie(3, "brain gemerkt", brain=_merk)]


def test_zonder_migraties_blijft_alles_zoals_het_was(opzet):
    config, *_ = opzet
    voor = config.read_text()
    assert migraties.migreer(config) == [] and config.read_text() == voor
    assert instellingen.laad(config)["versie"] == 1


def test_migreren_maakt_back_ups_en_draait_een_keer(opzet):
    config, brain, tmp = opzet
    voor = config.read_text()
    assert migraties.migreer(config, migraties=STAPPEN) == ["toon omgezet", "brain gemerkt"]
    inst = instellingen.laad(config)
    assert inst["versie"] == 3 and inst["toon"] == "Kort" and (brain / "gemigreerd.txt").exists()
    reserves = list((tmp / "staat" / "migratie-backups").iterdir())
    assert any(r.name.startswith("vor.yaml.v1-") and r.read_text() == voor for r in reserves)
    assert any(r.name.endswith(".tar.gz") for r in reserves)
    assert migraties.migreer(config, migraties=STAPPEN) == []
    assert migraties.draai_terug() and config.read_text() == voor
    assert migraties.draai_terug() is False


def test_een_migratie_die_vor_yaml_stuk_maakt_wordt_niet_opgeslagen(opzet):
    config, *_ = opzet
    voor = config.read_text()
    with pytest.raises(MigratieFout, match="Niet opgeslagen"):
        migraties.migreer(config, migraties=[Migratie(2, "fout", yaml=lambda r: {**r, "naam": ""})])
    assert config.read_text() == voor


def test_een_nieuwere_vor_yaml_wordt_geweigerd(opzet):
    config, *_ = opzet
    config.write_text(config.read_text() + "versie: 9\n")
    with pytest.raises(MigratieFout, match="versie 9"):
        migraties.migreer(config)


def test_opslaan_schrijft_versie_1_niet_op(opzet, tmp_path):
    config, *_ = opzet
    uit = tmp_path / "nieuw.yaml"
    instellingen.opslaan(instellingen.laad(config), uit)
    assert "versie" not in yaml.safe_load(uit.read_text())
