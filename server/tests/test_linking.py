"""Linking chats to profiles with the owner's approval (ADR 0007)."""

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


def test_without_window_gets_a_unknown_chat_nothing(k):
    assert k.register_chat("telegram", 555, "someone") == {"status": "unknown"}
    assert k.profile_of("telegram", 555) is None
    assert k.overview()["waiting"] is None


def test_full_link_flow_with_approval(k):
    k.open_window("family")
    a = k.register_chat("telegram", -1001234, "groep Thuis")
    assert a["status"] == "wait" and a["new"] and len(a["code"]) == 6 and a["profile"] == "family"
    assert k.profile_of("telegram", -1001234) is None  # not linked yet: waits for approval
    # The same chat again: the same code, no new one.
    b = k.register_chat("telegram", -1001234, "groep Thuis")
    assert b["code"] == a["code"] and b["new"] is False
    # A second chat while waiting is ignored.
    assert k.register_chat("telegram", 777, "intruder") == {"status": "unknown"}
    with pytest.raises(LinkError, match="not correct"):
        k.approve("AAAAAA")
    assert k.profile_of("telegram", -1001234) is None
    r = k.approve(a["code"].lower())  # upper case does not matter
    assert r["profile"] == "family" and r["key"] == "telegram:-1001234"
    assert k.profile_of("telegram", -1001234) == "family"
    o = k.overview()
    assert o["window"] is None and o["waiting"] is None
    assert k.register_chat("telegram", 777, "intruder") == {"status": "unknown"}  # venster is dicht
    assert k.register_chat("telegram", -1001234, "group")["status"] == "linked"


def test_reject_close_the_window(k):
    k.open_window("family")
    code = k.register_chat("telegram", 5, "x")["code"]
    assert k.reject()["key"] == "telegram:5"
    assert k.profile_of("telegram", 5) is None
    with pytest.raises(LinkError, match="no chat is waiting"):
        k.approve(code)
    assert k.register_chat("telegram", 5, "x") == {"status": "unknown"}


def test_window_expires_after_tien_minutes(k, clock):
    k.open_window("family")
    code = k.register_chat("telegram", 5, "x")["code"]
    clock.plus(minutes=11)
    assert k.register_chat("telegram", 6, "y") == {"status": "unknown"}
    with pytest.raises(LinkError, match="no chat is waiting"):
        k.approve(code)
    assert k.overview()["window"] is None


def test_only_existing_other_profiles_have_a_window(k):
    with pytest.raises(LinkError, match="does not exist"):
        k.open_window("unknown")
    with pytest.raises(LinkError, match="link-direct"):
        k.open_window("me")


def test_invalid_chat_becomes_refused(k):
    for bad in ("telegram;rm -rf", "", "Telegram", "x" * 80):
        with pytest.raises(LinkError):
            k.link_direct("family", bad, "1")
    with pytest.raises(LinkError):
        k.link_direct("family", "telegram", "1 2")


def test_file_is_private_and_damage_becomes_reported(k):
    k.link_direct("me", "telegram", 1)
    assert stat.S_IMODE(k.path.stat().st_mode) == 0o600
    k.path.write_text("{kapot")
    with pytest.raises(LinkError, match="damaged"):
        k.profile_of("telegram", 1)


def test_owner_becomes_once_linked(k):
    assert k.ensure_owner("telegram", 42) is True
    assert k.ensure_owner("telegram", 99) is False  # `me` already has a chat: no second one silently
    assert k.profile_of("telegram", 42) == "me" and k.profile_of("telegram", 99) is None
    assert k.chats_of("me") == ["telegram:42"]


def test_unlinking_and_the_last_own_chat_remains(k):
    k.link_direct("me", "telegram", 1)
    k.link_direct("family", "telegram", 2)
    k.link_direct("family", "telegram", 3)
    with pytest.raises(LinkError, match="lock yourself out"):
        k.unlinking("me")
    with pytest.raises(LinkError, match="lock yourself out"):
        k.unlinking("telegram:1")
    assert sorted(k.unlinking("family")) == ["telegram:2", "telegram:3"]
    k.link_direct("me", "telegram", 9)
    assert k.unlinking("telegram:1") == ["telegram:1"]
    with pytest.raises(LinkError, match="nothing found"):
        k.unlinking("telegram:404")


def test_chat_of_removed_profile_has_no_access(tmp_path, clock):
    k = Links(tmp_path / "s", ["family"], now=clock)
    k.link_direct("family", "telegram", 2)
    without = Links(tmp_path / "s", [], now=clock)  # profile is no longer in vor.yaml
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
    base = ["--config", str(config)]
    assert cli.main([*base, "profile", "link-direct", "me", "telegram:1", "--label", "me"]) == 0
    assert cli.main([*base, "profile", "link", "family"]) == 0
    k = Links(tmp_path / "state", ["family"])
    code = k.register_chat("telegram", -100, "groep Thuis")["code"]
    capsys.readouterr()
    assert cli.main([*base, "profile", "links"]) == 0
    out = capsys.readouterr().out
    assert f"code {code}" in out and "me: telegram:1" in out
    assert cli.main([*base, "profile", "approve", "FOUT00"]) == 2
    assert cli.main([*base, "profile", "approve", code]) == 0
    assert k.profile_of("telegram", -100) == "family"
    assert cli.main([*base, "profile", "unlink", "family"]) == 0
    assert cli.main([*base, "profile", "link", "exists-not"]) == 2


def test_check_shows_links_and_waiting_chat(config, tmp_path):
    inst = settings.load(config)
    inst["proactive"]["telegram"] = True
    without = {c.name + c.status: c for c in check_mod._link_checks(inst)}
    assert any("link-direct" in c.solution for c in without.values())
    k = Links(tmp_path / "state", ["family"])
    k.link_direct("me", "telegram", 1)
    k.open_window("family")
    code = k.register_chat("telegram", 2, "x")["code"]
    items = check_mod._link_checks(inst)
    assert any(c.name == "links" and c.status == check_mod.OK for c in items)
    assert any(c.name == "linking" and code in c.solution for c in items)


def test_check_makes_no_dirs_on(config, tmp_path):
    inst = settings.load(config)
    check_mod._link_checks(inst)
    assert not (tmp_path / "state").exists()
