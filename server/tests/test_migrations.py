"""Migrations: backup first, once, never save halfway, and reversible."""

import shutil
from pathlib import Path

import pytest
import yaml

from vor_mcp import settings, migrations
from vor_mcp.migrations import Migration, MigrationError

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def scaffold(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations.update, "state_dir", lambda: tmp_path / "local")
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    config = tmp_path / "vor.yaml"
    config.write_text(yaml.safe_dump({"name": "Anna", "paths": {"brain": str(brain), "state": str(tmp_path / "state")}}))
    return config, brain, tmp_path


def _rename(raw):
    return {**raw, "tone": "Short"}


def _mark(brain):
    (brain / "migrated.txt").write_text("yes")


STEPS = [Migration(2, "tone converted", yaml=_rename), Migration(3, "brain marked", brain=_mark)]


def test_without_migrations_remains_alles_like_the_was(scaffold):
    config, *_ = scaffold
    before_ = config.read_text()
    assert migrations.migrate(config, migrations=[]) == [] and config.read_text() == before_
    assert settings.load(config)["version"] == 1


def test_migrate_makes_back_ups_and_runs_a_time(scaffold):
    config, brain, tmp = scaffold
    before_ = config.read_text()
    assert migrations.migrate(config, migrations=STEPS) == ["tone converted", "brain marked"]
    inst = settings.load(config)
    assert inst["version"] == 3 and inst["tone"] == "Short" and (brain / "migrated.txt").exists()
    reserves = list((tmp / "state" / "migration-backups").iterdir())
    assert any(r.name.startswith("vor.yaml.v1-") and r.read_text() == before_ for r in reserves)
    assert any(r.name.endswith(".tar.gz") for r in reserves)
    assert migrations.migrate(config, migrations=STEPS) == []
    assert migrations.run_back() and config.read_text() == before_
    assert migrations.run_back() is False


def test_a_migration_die_vor_yaml_piece_makes_becomes_not_stored(scaffold):
    config, *_ = scaffold
    before_ = config.read_text()
    with pytest.raises(MigrationError, match="Not saved"):
        migrations.migrate(config, migrations=[Migration(2, "error", yaml=lambda r: {**r, "name": ""})])
    assert config.read_text() == before_


def test_a_newer_vor_yaml_becomes_refused(scaffold):
    config, *_ = scaffold
    config.write_text(config.read_text() + "version: 9\n")
    with pytest.raises(MigrationError, match="version 9"):
        migrations.migrate(config)


def test_save_writes_version_1_not_on(scaffold, tmp_path):
    config, *_ = scaffold
    out = tmp_path / "new.yaml"
    settings.save(settings.load(config), out)
    assert "version" not in yaml.safe_load(out.read_text())
