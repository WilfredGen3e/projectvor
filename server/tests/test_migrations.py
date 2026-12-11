"""Migraties: eerst een back-up, één keer, nooit half opslaan, en terug te draaien."""

import shutil
from pathlib import Path

import pytest
import yaml

from vor_mcp import settings, migrations
from vor_mcp.migrations import Migration, MigrationError

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def scaffold(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations.update, "state_map", lambda: tmp_path / "local")
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    config = tmp_path / "vor.yaml"
    config.write_text(yaml.safe_dump({"name": "Anna", "paths": {"brain": str(brain), "state": str(tmp_path / "state")}}))
    return config, brain, tmp_path


def _hernoem(raw):
    return {**raw, "show": "Short"}


def _merk(brain):
    (brain / "gemigreerd.txt").write_text("yes")


STEPS = [Migration(2, "toon omgezet", yaml=_hernoem), Migration(3, "brain gemerkt", brain=_merk)]


def test_without_migrations_remains_alles_zoals_het_was(scaffold):
    config, *_ = scaffold
    before_ = config.read_text()
    assert migrations.migrate(config) == [] and config.read_text() == before_
    assert settings.load(config)["version"] == 1


def test_migreren_makes_back_ups_en_runs_een_keer(scaffold):
    config, brain, tmp = scaffold
    before_ = config.read_text()
    assert migrations.migrate(config, migrations=STEPS) == ["toon omgezet", "brain gemerkt"]
    inst = settings.load(config)
    assert inst["version"] == 3 and inst["show"] == "Short" and (brain / "gemigreerd.txt").exists()
    reserves = list((tmp / "state" / "migration-backups").iterdir())
    assert any(r.name.startswith("vor.yaml.v1-") and r.read_text() == before_ for r in reserves)
    assert any(r.name.endswith(".tar.gz") for r in reserves)
    assert migrations.migrate(config, migrations=STEPS) == []
    assert migrations.run_back() and config.read_text() == before_
    assert migrations.run_back() is False


def test_een_migration_die_vor_yaml_piece_makes_becomes_not_stored(scaffold):
    config, *_ = scaffold
    before_ = config.read_text()
    with pytest.raises(MigrationError, match="Niet opgeslagen"):
        migrations.migrate(config, migrations=[Migration(2, "error", yaml=lambda r: {**r, "name": ""})])
    assert config.read_text() == before_


def test_een_nieuwere_vor_yaml_becomes_refused(scaffold):
    config, *_ = scaffold
    config.write_text(config.read_text() + "versie: 9\n")
    with pytest.raises(MigrationError, match="versie 9"):
        migrations.migrate(config)


def test_save_schrijft_version_1_not_on(scaffold, tmp_path):
    config, *_ = scaffold
    out = tmp_path / "new.yaml"
    settings.save(settings.load(config), out)
    assert "version" not in yaml.safe_load(out.read_text())
