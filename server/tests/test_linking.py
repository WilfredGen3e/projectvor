"""Koppelen van chats aan profielen met akkoord van de eigenaar (ADR 0007)."""

import json
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from vor_mcp import check as check_mod
from vor_mcp import cli, settings
from vor_mcp.linking import LinkError, Links


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t

    def plus(self, **kw):
        self.t += timedelta(**kw)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def k(tmp_path, clock):
    return Links(tmp_path / "state", ["family", "haar"], now=clock)


def test_without_window_gets_een_onbekende_chat_nothing(k):
    assert k.registration("telegram", 555, "iemand") == {"status": "unknown"}
    assert k.profile_of("telegram", 555) is None
    assert k.overview()["waiting"] is None


def test_volledige_link_flow_with_agreement(k):
    k.open_window("family")
    a = k.registration("telegram", -1001234, "groep Thuis")
    assert a["status"] == "wait" and a["new"] and len(a["code"]) == 6 and a["profile"] == "family"
    assert k.profile_of("telegram", -1001234) is None  # nog niet gekoppeld: wacht op akkoord
    # Dezelfde chat nogmaals: dezelfde code, geen nieuwe.
    b = k.registration("telegram", -1001234, "groep Thuis")
    assert b["code"] == a["code"] and b["new"] is False
    # Een tweede chat tijdens het wachten wordt genegeerd.
    assert k.registration("telegram", 777, "indringer") == {"status": "unknown"}
    with pytest.raises(LinkError, match="klopt niet"):
        k.agreement("AAAAAA")
    assert k.profile_of("telegram", -1001234) is None
    r = k.agreement(a["code"].lower())  # hoofdletters maken niet uit
    assert r["profile"] == "family" and r["key"] == "telegram:-1001234"
    assert k.profile_of("telegram", -1001234) == "family"
    o = k.overview()
    assert o["window"] is None and o["waiting"] is None
    assert k.registration("telegram", 777, "indringer") == {"status": "unknown"}  # venster is dicht
    assert k.registration("telegram", -1001234, "group")["status"] == "linked"


def test_reject_close_het_window(k):
    k.open_window("family")
    code = k.registration("telegram", 5, "x")["code"]
    assert k.reject()["key"] == "telegram:5"
    assert k.profile_of("telegram", 5) is None
    with pytest.raises(LinkError, match="wacht geen chat"):
        k.agreement(code)
    assert k.registration("telegram", 5, "x") == {"status": "unknown"}


def test_window_verloopt_after_tien_minutes(k, clock):
    k.open_window("family")
    code = k.registration("telegram", 5, "x")["code"]
    clock.plus(minutes=11)
    assert k.registration("telegram", 6, "y") == {"status": "unknown"}
    with pytest.raises(LinkError, match="wacht geen chat"):
        k.agreement(code)
    assert k.overview()["window"] is None


def test_alleen_bestaande_andere_profiles_hebben_een_window(k):
    with pytest.raises(LinkError, match="bestaat niet"):
        k.open_window("unknown")
    with pytest.raises(LinkError, match="link-direct"):
        k.open_window("me")


def test_invalid_chat_becomes_refused(k):
    for bad in ("telegram;rm -rf", "", "Telegram", "x" * 80):
        with pytest.raises(LinkError):
            k.link_direct("family", bad, "1")
    with pytest.raises(LinkError):
        k.link_direct("family", "telegram", "1 2")


def test_file_is_private_en_beschadiging_becomes_reported(k):
    k.link_direct("me", "telegram", 1)
    assert stat.S_IMODE(k.path.stat().st_mode) == 0o600
    k.path.write_text("{kapot")
    with pytest.raises(LinkError, match="beschadigd"):
        k.profile_of("telegram", 1)


def test_owner_becomes_once_linked(k):
    assert k.ensure_owner("telegram", 42) is True
    assert k.ensure_owner("telegram", 99) is False  # `ik` heeft al een chat: geen tweede stilletjes
    assert k.profile_of("telegram", 42) == "me" and k.profile_of("telegram", 99) is None
    assert k.chats_of("me") == ["telegram:42"]


def test_unlinking_en_de_last_own_chat_remains(k):
    k.link_direct("me", "telegram", 1)
    k.link_direct("family", "telegram", 2)
    k.link_direct("family", "telegram", 3)
    with pytest.raises(LinkError, match="buitensluiten"):
        k.unlinking("me")
    with pytest.raises(LinkError, match="buitensluiten"):
        k.unlinking("telegram:1")
    assert sorted(k.unlinking("family")) == ["telegram:2", "telegram:3"]
    k.link_direct("me", "telegram", 9)
    assert k.unlinking("telegram:1") == ["telegram:1"]
    with pytest.raises(LinkError, match="niets gevonden"):
        k.unlinking("telegram:404")


def test_chat_of_removed_profile_has_no_access(tmp_path, clock):
    k = Links(tmp_path / "s", ["family"], now=clock)
    k.link_direct("family", "telegram", 2)
    without = Links(tmp_path / "s", [], now=clock)  # profiel staat niet meer in vor.yaml
    assert without.profile_of("telegram", 2) is None


# ---------------------------------------------------------------- opdrachtregel en check


@pytest.fixture
def config(tmp_path):
    inst = settings.supplement({
        "name": "Alex", "profiles": {"family": {"name": "Family", "scopes": ["family"]}},
        "paths": {"brain": str(tmp_path / "brain"), "runtime": str(tmp_path / "rt"), "env": str(tmp_path / "env"),
                  "profiles": str(tmp_path / "pf"), "state": str(tmp_path / "state")},
    })
    path = tmp_path / "vor.yaml"
    settings.save(inst, path)
    return path


def test_cli_link_flow(config, tmp_path, capsys):
    basis = ["--config", str(config)]
    assert cli.main([*basis, "profile", "link-direct", "me", "telegram:1", "--label", "me"]) == 0
    assert cli.main([*basis, "profile", "link", "family"]) == 0
    k = Links(tmp_path / "state", ["family"])
    code = k.registration("telegram", -100, "groep Thuis")["code"]
    capsys.readouterr()
    assert cli.main([*basis, "profile", "links"]) == 0
    out = capsys.readouterr().out
    assert f"code {code}" in out and "ik: telegram:1" in out
    assert cli.main([*basis, "profile", "agreement", "FOUT00"]) == 2
    assert cli.main([*basis, "profile", "agreement", code]) == 0
    assert k.profile_of("telegram", -100) == "family"
    assert cli.main([*basis, "profile", "unlink", "family"]) == 0
    assert cli.main([*basis, "profile", "link", "exists-not"]) == 2


def test_check_shows_links_en_wachtende_chat(config, tmp_path):
    inst = settings.load(config)
    inst["proactive"]["telegram"] = True
    without = {c.name + c.status: c for c in check_mod._link_checks(inst)}
    assert any("link-direct" in c.solution for c in without.values())
    k = Links(tmp_path / "state", ["family"])
    k.link_direct("me", "telegram", 1)
    k.open_window("family")
    code = k.registration("telegram", 2, "x")["code"]
    items = check_mod._link_checks(inst)
    assert any(c.name == "links" and c.status == check_mod.OK for c in items)
    assert any(c.name == "linking" and code in c.solution for c in items)


def test_check_makes_no_dirs_on(config, tmp_path):
    inst = settings.load(config)
    check_mod._link_checks(inst)
    assert not (tmp_path / "state").exists()
