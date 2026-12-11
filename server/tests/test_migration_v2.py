"""Migration 2: the Dutch data format (before ADR 0013) becomes the English one. Fixtures are made-up data."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from vor_mcp import legacy, migration_v2, migrations, settings
from vor_mcp.memory import Memory

REPO = Path(__file__).resolve().parents[2]

OLD_NOTE = """---
id: K-000001
schema_versie: 1
type: kennis
titel: 'Sportdag dinsdag: hardlopen'
kader: huis_sport_hobby
onderwerpen: [sport, hardlopen]
zekerheid: 0.9
bevestigingen: 0
herkomst: gebruiker_expliciet
status: actief
aangemaakt: 2026-12-09
laatst_bevestigd: 2026-12-09
laatst_gebruikt: 2026-12-10
bronnen: ['gesprek:2026-12-09']
relaties:
- {soort: over, doel: P-000001}
---
De vaste sportdag is dinsdag.
"""
OLD_PERSON = OLD_NOTE.replace("K-000001", "P-000001").replace("kennis", "persoon").replace("kader: huis_sport_hobby\n", "")
OLD_JOURNAL = """---
id: D-2026-12-09
schema_versie: 1
type: dagboek
titel: Dagboek 2026-12-09
status: actief
aangemaakt: 2026-12-09
relaties:
- {soort: over, doel: K-000001}
---
# Dagboek 2026-12-09
- 20:00 iets gebeurd [[K-000001]]
"""
OLD_YAML = """naam: Alex
taal: Nederlands
tijdzone: Europe/Amsterdam
toon: Kort maar warm
tegenspraak: belangrijk
werkwijze: {stap_voor_stap: true, eerlijk_over_onzekerheid: true, verbanden_leggen: true, avond_formaat: false}
kaders: [gezin, homelab]
autonomie: voorstel
budget: {melden_vanaf: 80, leren_per_week: 5, achtergrond_stopt_bij: {zevendaags: 70, vijfuurs: 80}}
proactief: {telegram: false, briefing: '07:00', avondvraag: '20:00', stilte: ['21:00', '07:00'], max_berichten_per_dag: 3}
profielen:
  gezin: {naam: Gezin, kaders: [gezin]}
koppelingen: {github: false, home_assistant: false}
paden: {brain: BRAIN, runtime: RUNTIME, env: ENV, beheer: ADMIN, profielen: PROFILES, staat: STATE}
"""


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def old(tmp_path, monkeypatch):
    """A Dutch installation: vor.yaml, brain, state directory and user state directory."""
    monkeypatch.setattr(migrations.update, "state_dir", lambda: tmp_path / "userstate")
    brain, state = tmp_path / "brain", tmp_path / "state"
    for d in ("kennis", "mensen", "dagboek", "archief", "inbox"):
        (brain / d).mkdir(parents=True)
    _write(brain / "kennis" / "K-000001-sportdag.md", OLD_NOTE)
    _write(brain / "mensen" / "P-000001-anna.md", OLD_PERSON)
    _write(brain / "dagboek" / "D-2026-12-09.md", OLD_JOURNAL)
    _write(brain / "inbox" / "2026-12-09-1.md", "---\nontvangen: 2026-12-09T10:00:00\nbron: telegram\nprofiel: gezin\nkaders: gezin\n---\nboodschappen\n")
    _write(brain / "INDEX.md", "# Geheugenindex\n")
    _write(brain / ".gitignore", ".vor/index.db\n.vor/schrijf.lock\n")
    _write(brain / ".vor" / "config.yaml", "schema_versie: 1\nstartwaarden:\n  gebruiker_expliciet: 0.9\n  afgeleid: 0.3\n"
           "halveringstijden:\n  kennis: 365\n  dagboek: null\narchief:\n  drempel: 0.2\n  dagen_onbruik: 180\nonderwerpen: []\n")
    _write(brain / ".vor" / "teller.json", '{"K": 1, "P": 1}')
    _write(brain / ".vor" / "profielkaart.md", "<!-- bijgewerkt: 2026-12-09 -->\nAnna loopt.\n")
    _write(brain / ".vor" / "slaapfase.json", "{}")
    _write(brain / ".vor" / "index.db", "stale")
    _write(brain / ".vor" / "gegenereerd.yaml", "kaders: [gezin]\n")
    _write(brain / ".vor" / "log" / "2026-12.jsonl",
           json.dumps({"t": "2026-12-09T10:00:00", "actie": "aanmaak", "id": "K-000001", "door": "vor-mcp"}) + "\n"
           + json.dumps({"t": "2026-12-09T10:01:00", "actie": "zoek", "vraag": "sport", "ids": ["K-000001"], "door": "hook"}) + "\n"
           + json.dumps({"t": "2026-12-09T10:02:00", "actie": "slaapfase", "gearchiveerd": 0, "gebruik": 2, "door": "slaapfase"}) + "\n")
    subprocess.run(["git", "init", "-q", str(brain)], check=True)
    subprocess.run(["git", "-C", str(brain), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(brain), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "old"], check=True)

    _write(state / "koppelingen.json", json.dumps({"koppelingen": {"telegram:1": {"profiel": "ik", "label": "eigenaar", "gekoppeld": "2026-12-09"}},
                                                    "venster": None, "wachtend": {"sleutel": "telegram:2", "code": "ABC123", "profiel": "gezin", "label": "x", "sinds": "t"}}))
    _write(state / "sessies.json", json.dumps({"telegram:1": {"id": "s", "dag": "2026-12-10", "beurten": 2}}))
    _write(state / "jobs.json", json.dumps([{"id": 1, "tekst": "bel", "wanneer": "wekelijks do 09:00", "volgende": "2026-12-10T09:00:00+01:00"},
                                             {"id": 2, "tekst": "eet", "wanneer": "dagelijks 18:00", "volgende": "x"}]))
    _write(state / "leerbudget.jsonl", json.dumps({"tijd": "t", "taak": "leraar", "soort": "leren", "punten": 2.0}) + "\n")
    _write(state / "limiet.json", json.dumps({"bijgewerkt": "t", "vensters": [{"soort": "seven_day", "procent": 48, "reset": "r"}]}))
    _write(state / "avondvraag.json", json.dumps({"tijd": "t", "tekst": "Goedenavond"}))
    _write(state / "waak.json", json.dumps({"gemeld": {"limiet:seven_day": "t", "storing:brug": "t"}}))
    _write(state / "leer-meldingen.json", "{}")
    _write(state / "meldingen-2026-12-09", "2")
    _write(state / "skill-gebruik-1-weekmenu-x.json", json.dumps({"skill": "weekmenu", "tijd": "t"}))
    _write(state / "skills" / "actief" / "weekmenu" / "vor.json", json.dumps({"klasse": "A", "door": "slaapfase", "gebruikt": 3, "proef_tot": None}))
    _write(state / "skills" / "concepten" / ".gitkeep", "")
    _write(state / "skills" / "geweigerd.json", json.dumps([{"naam": "x", "bewijs": ["L-1"], "reden": "r", "tijd": "t"}]))
    _write(state / "toets" / "vragen.yaml", "- vraag: Wat?\n  verwacht: dit\n  notitie: K-000001\n")
    _write(state / "toets" / "resultaten" / "20261209-220000-draai.json",
           json.dumps({"tijd": "t", "versie": "v", "modus": "draai", "vragen": [{"nr": 1, "vraag": "Wat?", "oordeel": True}]}))
    _write(tmp_path / "userstate" / "vorige-versie", "abc\n")
    _write(tmp_path / "userstate" / "update.json", json.dumps({"gecontroleerd": "t", "achter": 0, "nieuw": [], "fout": None}))
    _write(tmp_path / "userstate" / "kennis-per-vraag" / "s.beurten", "3")

    config = _write(tmp_path / "vor.yaml", OLD_YAML.replace("BRAIN", str(brain)).replace("RUNTIME", str(tmp_path / "rt"))
                    .replace("ENV", str(tmp_path / "env")).replace("ADMIN", str(tmp_path / "www"))
                    .replace("PROFILES", str(tmp_path / "profiles")).replace("STATE", str(state)))
    return config, brain, state, tmp_path / "userstate"


def test_vor_yaml_gets_english_keys_and_values():
    new = migration_v2.yaml_v2(yaml.safe_load(OLD_YAML))
    assert new["name"] == "Alex" and new["language"] == "Dutch" and new["tone"] == "Short but warm"
    assert new["pushback"] == "important" and new["autonomy"] == "proposal" and new["scopes"] == ["gezin", "homelab"]
    assert new["workflow"]["step_by_step"] is True and new["budget"]["background_stops_at"] == {"seven_day": 70, "five_hour": 80}
    assert new["proactive"]["quiet_hours"] == ["21:00", "07:00"] and new["proactive"]["evening_question"] == "20:00"
    assert new["profiles"]["gezin"] == {"name": "Gezin", "scopes": ["gezin"]}
    assert set(new["paths"]) == {"brain", "runtime", "env", "admin", "profiles", "state"}
    assert migration_v2.yaml_v2(new) == new                      # twice is the same


def test_full_migration_gives_a_brain_the_new_code_reads(old):
    config, brain, state, user_state = old
    assert migrations.migrate(config) == [migration_v2.DESCRIPTION]
    inst = settings.load(config)
    assert inst["version"] == 2 and inst["name"] == "Alex" and inst["paths"]["state"] == str(state)

    assert (brain / "knowledge" / "K-000001-sportdag.md").exists() and not (brain / "kennis").exists()
    g = Memory(brain, commit=False)
    try:
        note = g.read("K-000001")
        assert note["type"] == "knowledge" and note["status"] == "active" and note["origin"] == "user_explicit"
        assert note["scope"] == "huis_sport_hobby" and abs(note["certainty"] - 0.9) < 0.05
        assert "about" in [r["kind"] for r in note["relations"]]
        assert g.search("sportdag")["count"] >= 1
        assert g.read("D-2026-12-09")["title"] == "Journal 2026-12-09"
    finally:
        g.close()
    assert "conversation:2026-12-09" in (brain / "knowledge" / "K-000001-sportdag.md").read_text()
    assert (brain / ".vor" / "counter.json").exists() and (brain / ".vor" / "profile-card.md").exists()
    assert not (brain / ".vor" / "slaapfase.json").exists() and not (brain / ".vor" / "gegenereerd.yaml").exists()
    assert "updated:" in (brain / ".vor" / "profile-card.md").read_text()
    cfg = yaml.safe_load((brain / ".vor" / "config.yaml").read_text())
    assert cfg["start_values"] == {"user_explicit": 0.9, "derived": 0.3} and cfg["archive"]["days_unused"] == 180
    assert cfg["half_lives"]["journal"] is None
    log = [json.loads(line) for line in (brain / ".vor" / "log" / "2026-12.jsonl").read_text().splitlines()]
    assert [r["action"] for r in log][:3] == ["creation", "search", "sleep_phase"]
    assert log[1]["query"] == "sport" and log[1]["by"] == "hook" and log[2]["archived"] == 0
    assert "write.lock" in (brain / ".gitignore").read_text()
    inbox = (brain / "inbox" / "2026-12-09-1.md").read_text()
    assert "received:" in inbox and "scopes: gezin" in inbox and "profile: gezin" in inbox

    links = json.loads((state / "links.json").read_text())
    assert links["links"]["telegram:1"] == {"profile": "me", "label": "eigenaar", "linked": "2026-12-09"}
    assert links["waiting"]["key"] == "telegram:2" and links["window"] is None
    assert json.loads((state / "sessions.json").read_text())["telegram:1"] == {"id": "s", "day": "2026-12-10", "turns": 2}
    jobs = json.loads((state / "jobs.json").read_text())
    assert [(j["text"], j["when"]) for j in jobs] == [("bel", "weekly thu 09:00"), ("eet", "daily 18:00")]
    assert json.loads((state / "learn-budget.jsonl").read_text()) == {"time": "t", "task": "leraar", "kind": "learning", "points": 2.0}
    assert json.loads((state / "limit.json").read_text())["windows"] == [{"kind": "seven_day", "percent": 48, "reset": "r"}]
    assert json.loads((state / "evening-question.json").read_text()) == {"time": "t", "text": "Goedenavond"}
    assert json.loads((state / "watch.json").read_text()) == {"reported": {"limit:seven_day": "t", "outage:bridge": "t"}}
    assert (state / "learn-notifications.json").exists() and (state / "notifications-2026-12-09").exists()
    assert json.loads((state / "skill-usage-1-weekmenu-x.json").read_text()) == {"skill": "weekmenu", "time": "t"}
    meta = json.loads((state / "skills" / "active" / "weekmenu" / "vor.json").read_text())
    assert meta == {"tier": "A", "by": "sleep_phase", "used": 3, "trial_until": None}
    assert json.loads((state / "skills" / "refused.json").read_text())[0] == {"name": "x", "evidence": ["L-1"], "reason": "r", "time": "t"}
    assert yaml.safe_load((state / "evals" / "questions.yaml").read_text()) == [{"query": "Wat?", "expected": "dit", "note": "K-000001"}]
    result = json.loads((state / "evals" / "results" / "20261209-220000-run.json").read_text())
    assert result["mode"] == "run" and result["questions"][0]["query"] == "Wat?"
    assert (user_state / "prior-version").exists() and (user_state / "knowledge-per-query" / "s.turns").exists()
    assert json.loads((user_state / "update.json").read_text())["checked"] == "t"
    assert list((state / "migration-backups").glob("state-v1-*")) and list((state / "migration-backups").glob("*.tar.gz"))


def test_running_the_steps_again_changes_nothing(old):
    config, brain, state, user_state = old
    migrations.migrate(config)
    snapshot = {p: p.read_bytes() for p in list(brain.rglob("*")) + list(state.rglob("*")) if p.is_file()
                and ".git" not in p.parts and "migration-backups" not in p.parts}
    migration_v2.brain_v2(brain)
    migration_v2.state_v2(state)
    migration_v2.user_state_v2(user_state)
    after = {p: p.read_bytes() for p in list(brain.rglob("*")) + list(state.rglob("*")) if p.is_file()
             and ".git" not in p.parts and "migration-backups" not in p.parts}
    assert after == snapshot


def test_a_new_installation_is_not_changed_by_the_migration(tmp_path, monkeypatch):
    monkeypatch.setattr(migrations.update, "state_dir", lambda: tmp_path / "userstate")
    import shutil
    brain = tmp_path / "brain"
    shutil.copytree(REPO / "brain-template", brain)
    subprocess.run(["git", "init", "-q", str(brain)], check=True)
    config = tmp_path / "vor.yaml"
    config.write_text(yaml.safe_dump({"name": "Anna", "paths": {"brain": str(brain), "state": str(tmp_path / "state")}}))
    before = {p.relative_to(brain): p.read_bytes() for p in brain.rglob("*") if p.is_file() and ".git" not in p.parts}
    migrations.migrate(config)
    after = {p.relative_to(brain): p.read_bytes() for p in brain.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert after == before and settings.load(config)["version"] == 2


def test_every_dutch_unit_has_a_replacement_in_the_repo():
    names = {p.name for p in (REPO / "deploy" / "systemd").iterdir()}
    for new in legacy.UNITS.values():
        assert new in names or new + ".template" in names, new
