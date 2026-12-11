"""Tests voor de waakhond: melden bij een verandering, nooit dubbel, niets afboeken wat niet verstuurd is."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from vor_mcp import settings, limit, units, watch

BUDGET = {"notify_from": 80, "background_stops_at": {"seven_day": 70, "five_hour": 80}}
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def inst(tmp_path):
    return {"paths": {"state": str(tmp_path)}, "budget": BUDGET}


def measure(tmp_path, now=NOW, minutes_ago=1, **procenten):
    (tmp_path).mkdir(parents=True, exist_ok=True)
    time = now - timedelta(minutes=minutes_ago)
    (tmp_path / "limit.json").write_text(json.dumps({
        "updated": time.isoformat().replace("+00:00", "Z"),
        "windows": [{"kind": k, "percent": v, "reset": "2026-12-14T19:00:00Z"} for k, v in procenten.items()]}))


class Telegram:
    def __init__(self, works=True):
        self.works, self.messages = works, []

    def __call__(self, text, outage):
        self.messages.append((text, outage))
        return self.works


def good(unit, exists=False):
    return {"vor-bridge.service": "active", "vor-sleep-phase.service": "inactive"}.get(unit)


def ronde(tmp_path, tg, now=NOW, active=good, **kw):
    out = SimpleNamespace(write=lambda *_: None, flush=lambda: None)
    return watch.watch(inst(tmp_path), now=now, send=tg, active=active, out=out, **kw)


def test_reports_een_limit_een_keer_en_boekt_pas_af_if_het_sent_is(tmp_path):
    measure(tmp_path, seven_day=83, five_hour=20)
    tg = Telegram()
    assert len(ronde(tmp_path, tg)) == 1
    assert "Je zevendaagse limiet staat op 83% (reset" in tg.messages[0][0] and tg.messages[0][1] is False
    assert "BackgroundWork" in tg.messages[0][0]  # 83 ≥ 70: het achtergrondwerk staat al stil
    ronde(tmp_path, tg)
    assert len(tg.messages) == 1  # geen herhaling elk kwartier

    measure(tmp_path, seven_day=83)
    broken = Telegram(works=False)  # stilte of daglimiet: niet verstuurd
    (tmp_path / "watch.json").unlink()
    ronde(tmp_path, broken)
    ronde(tmp_path, broken)
    assert len(broken.messages) == 2  # er wordt opnieuw geprobeerd, niets is als gemeld afgeboekt


def test_again_notify_pas_after_een_duidelijke_daling(tmp_path):
    tg = Telegram()
    measure(tmp_path, seven_day=82)
    ronde(tmp_path, tg)
    measure(tmp_path, seven_day=77)  # net onder de grens, binnen de hysterese van 5: nog niet "weer rustig"
    ronde(tmp_path, tg)
    measure(tmp_path, seven_day=81)
    ronde(tmp_path, tg)
    assert len(tg.messages) == 1
    measure(tmp_path, seven_day=40)  # reset: weer rustig
    ronde(tmp_path, tg)
    measure(tmp_path, seven_day=85)
    ronde(tmp_path, tg)
    assert len(tg.messages) == 2


def test_former_of_ontbrekende_measurement_reports_nothing_en_boekt_nothing_af(tmp_path):
    tg = Telegram()
    assert ronde(tmp_path, tg) == []  # geen bestand
    measure(tmp_path, seven_day=90)
    ronde(tmp_path, tg)
    measure(tmp_path, minutes_ago=300, seven_day=90)  # oud
    ronde(tmp_path, tg)
    assert len(tg.messages) == 1 and watch.read_state(tmp_path)  # de melding blijft als gemeld staan


def test_outage_bridge_goes_by_quiet_hours_en_becomes_daily_herinnerd(tmp_path):
    def broken(unit, exists=False):
        return {"vor-bridge.service": "inactive" if not exists else "yes", "vor-sleep-phase.service": "inactive"}.get(unit)

    tg = Telegram()
    ronde(tmp_path, tg, active=broken)
    assert tg.messages[0][1] is True and "brug draait niet" in tg.messages[0][0]
    ronde(tmp_path, tg, active=broken, now=NOW + timedelta(hours=2))
    assert len(tg.messages) == 1
    ronde(tmp_path, tg, active=broken, now=NOW + timedelta(hours=25))
    assert len(tg.messages) == 2
    ronde(tmp_path, tg, active=good, now=NOW + timedelta(hours=26))  # hersteld: staat opgeruimd
    assert watch.read_state(tmp_path) == {}


def test_bridge_die_net_restart_is_no_outage_en_without_systemd_nothing(tmp_path):
    def restart(unit, exists=False):
        return {"vor-bridge.service": "activating" if not exists else "yes"}.get(unit)

    tg = Telegram()
    ronde(tmp_path, tg, active=restart)
    ronde(tmp_path, tg, active=lambda unit, exists=False: None)
    assert tg.messages == []


def test_resetmoment_is_nederlands_en_in_de_timezone_of_de_owner():
    assert watch._reset("2026-12-14T19:00:00Z") == " (reset ma 20:00)"
    assert watch._reset("2026-12-14T19:00:00Z", "Europe/Lisbon") == " (reset ma 19:00)"
    assert watch._reset(None) == "" and watch._reset("mess") == ""


def test_dry_stuurt_nothing_en_bewaart_nothing(tmp_path):
    measure(tmp_path, seven_day=90)
    tg = Telegram()
    assert len(ronde(tmp_path, tg, dry=True)) == 1
    assert tg.messages == [] and not (tmp_path / "watch.json").exists()


def test_may_background(tmp_path):
    i = inst(tmp_path)
    assert watch.may_background(i, NOW)[0] is True                     # geen meting: doorgaan
    measure(tmp_path, seven_day=40, five_hour=30)
    assert watch.may_background(i, NOW)[0] is True
    measure(tmp_path, seven_day=71, five_hour=30)
    may, reason = watch.may_background(i, NOW)
    assert may is False and "zevendaagse limiet op 71%" in reason
    measure(tmp_path, seven_day=40, five_hour=81)
    assert watch.may_background(i, NOW)[0] is False
    measure(tmp_path, minutes_ago=300, seven_day=99)
    assert watch.may_background(i, NOW)[0] is True                     # oude meting: we weten het niet


def test_budget_in_vor_yaml_becomes_checked():
    basis = settings.supplement({"name": "X"})
    assert not [f for f in settings.check(basis) if "budget" in f]
    broken = settings.supplement({"name": "X", "budget": {"notify_from": 120,
                                                              "background_stops_at": {"maandelijks": 5}}})
    errors = " ".join(settings.check(broken))
    assert "budget.notify_from-" in errors
    broken = settings.supplement({"name": "X", "budget": {"notify_from": 80,
                                                              "background_stops_at": {"maandelijks": 5}}})
    assert "background_stops_at" in " ".join(settings.check(broken))
