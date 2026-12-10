"""Tests voor de waakhond: melden bij een verandering, nooit dubbel, niets afboeken wat niet verstuurd is."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from vor_mcp import instellingen, limiet, units, waak

BUDGET = {"melden_vanaf": 80, "achtergrond_stopt_bij": {"zevendaags": 70, "vijfuurs": 80}}
NU = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def inst(tmp_path):
    return {"paden": {"staat": str(tmp_path)}, "budget": BUDGET}


def meet(tmp_path, nu=NU, minuten_geleden=1, **procenten):
    (tmp_path).mkdir(parents=True, exist_ok=True)
    tijd = nu - timedelta(minutes=minuten_geleden)
    (tmp_path / "limiet.json").write_text(json.dumps({
        "bijgewerkt": tijd.isoformat().replace("+00:00", "Z"),
        "vensters": [{"soort": k, "procent": v, "reset": "2026-12-14T19:00:00Z"} for k, v in procenten.items()]}))


class Telegram:
    def __init__(self, lukt=True):
        self.lukt, self.berichten = lukt, []

    def __call__(self, tekst, storing):
        self.berichten.append((tekst, storing))
        return self.lukt


def goed(unit, bestaat=False):
    return {"vor-brug.service": "active", "vor-slaapfase.service": "inactive"}.get(unit)


def ronde(tmp_path, tg, nu=NU, actief=goed, **kw):
    uit = SimpleNamespace(write=lambda *_: None, flush=lambda: None)
    return waak.waak(inst(tmp_path), nu=nu, stuur=tg, actief=actief, uit=uit, **kw)


def test_meldt_een_limiet_een_keer_en_boekt_pas_af_als_het_verstuurd_is(tmp_path):
    meet(tmp_path, seven_day=83, five_hour=20)
    tg = Telegram()
    assert len(ronde(tmp_path, tg)) == 1
    assert "Je zevendaagse limiet staat op 83% (reset" in tg.berichten[0][0] and tg.berichten[0][1] is False
    assert "Achtergrondwerk" in tg.berichten[0][0]  # 83 ≥ 70: het achtergrondwerk staat al stil
    ronde(tmp_path, tg)
    assert len(tg.berichten) == 1  # geen herhaling elk kwartier

    meet(tmp_path, seven_day=83)
    kapot = Telegram(lukt=False)  # stilte of daglimiet: niet verstuurd
    (tmp_path / "waak.json").unlink()
    ronde(tmp_path, kapot)
    ronde(tmp_path, kapot)
    assert len(kapot.berichten) == 2  # er wordt opnieuw geprobeerd, niets is als gemeld afgeboekt


def test_opnieuw_melden_pas_na_een_duidelijke_daling(tmp_path):
    tg = Telegram()
    meet(tmp_path, seven_day=82)
    ronde(tmp_path, tg)
    meet(tmp_path, seven_day=77)  # net onder de grens, binnen de hysterese van 5: nog niet "weer rustig"
    ronde(tmp_path, tg)
    meet(tmp_path, seven_day=81)
    ronde(tmp_path, tg)
    assert len(tg.berichten) == 1
    meet(tmp_path, seven_day=40)  # reset: weer rustig
    ronde(tmp_path, tg)
    meet(tmp_path, seven_day=85)
    ronde(tmp_path, tg)
    assert len(tg.berichten) == 2


def test_oude_of_ontbrekende_meting_meldt_niets_en_boekt_niets_af(tmp_path):
    tg = Telegram()
    assert ronde(tmp_path, tg) == []  # geen bestand
    meet(tmp_path, seven_day=90)
    ronde(tmp_path, tg)
    meet(tmp_path, minuten_geleden=300, seven_day=90)  # oud
    ronde(tmp_path, tg)
    assert len(tg.berichten) == 1 and waak.lees_staat(tmp_path)  # de melding blijft als gemeld staan


def test_storing_brug_gaat_door_stilte_en_wordt_dagelijks_herinnerd(tmp_path):
    def kapot(unit, bestaat=False):
        return {"vor-brug.service": "inactive" if not bestaat else "ja", "vor-slaapfase.service": "inactive"}.get(unit)

    tg = Telegram()
    ronde(tmp_path, tg, actief=kapot)
    assert tg.berichten[0][1] is True and "brug draait niet" in tg.berichten[0][0]
    ronde(tmp_path, tg, actief=kapot, nu=NU + timedelta(hours=2))
    assert len(tg.berichten) == 1
    ronde(tmp_path, tg, actief=kapot, nu=NU + timedelta(hours=25))
    assert len(tg.berichten) == 2
    ronde(tmp_path, tg, actief=goed, nu=NU + timedelta(hours=26))  # hersteld: staat opgeruimd
    assert waak.lees_staat(tmp_path) == {}


def test_brug_die_net_herstart_is_geen_storing_en_zonder_systemd_niets(tmp_path):
    def herstart(unit, bestaat=False):
        return {"vor-brug.service": "activating" if not bestaat else "ja"}.get(unit)

    tg = Telegram()
    ronde(tmp_path, tg, actief=herstart)
    ronde(tmp_path, tg, actief=lambda unit, bestaat=False: None)
    assert tg.berichten == []


def test_resetmoment_is_nederlands_en_in_de_tijdzone_van_de_eigenaar():
    assert waak._reset("2026-12-14T19:00:00Z") == " (reset ma 20:00)"
    assert waak._reset("2026-12-14T19:00:00Z", "Europe/Lisbon") == " (reset ma 19:00)"
    assert waak._reset(None) == "" and waak._reset("rommel") == ""


def test_droog_stuurt_niets_en_bewaart_niets(tmp_path):
    meet(tmp_path, seven_day=90)
    tg = Telegram()
    assert len(ronde(tmp_path, tg, droog=True)) == 1
    assert tg.berichten == [] and not (tmp_path / "waak.json").exists()


def test_mag_achtergrond(tmp_path):
    i = inst(tmp_path)
    assert waak.mag_achtergrond(i, NU)[0] is True                     # geen meting: doorgaan
    meet(tmp_path, seven_day=40, five_hour=30)
    assert waak.mag_achtergrond(i, NU)[0] is True
    meet(tmp_path, seven_day=71, five_hour=30)
    mag, reden = waak.mag_achtergrond(i, NU)
    assert mag is False and "zevendaagse limiet op 71%" in reden
    meet(tmp_path, seven_day=40, five_hour=81)
    assert waak.mag_achtergrond(i, NU)[0] is False
    meet(tmp_path, minuten_geleden=300, seven_day=99)
    assert waak.mag_achtergrond(i, NU)[0] is True                     # oude meting: we weten het niet


def test_budget_in_vor_yaml_wordt_gecontroleerd():
    basis = instellingen.aanvullen({"naam": "X"})
    assert not [f for f in instellingen.controleer(basis) if "budget" in f]
    kapot = instellingen.aanvullen({"naam": "X", "budget": {"melden_vanaf": 120,
                                                              "achtergrond_stopt_bij": {"maandelijks": 5}}})
    fouten = " ".join(instellingen.controleer(kapot))
    assert "budget.melden_vanaf" in fouten
    kapot = instellingen.aanvullen({"naam": "X", "budget": {"melden_vanaf": 80,
                                                              "achtergrond_stopt_bij": {"maandelijks": 5}}})
    assert "achtergrond_stopt_bij" in " ".join(instellingen.controleer(kapot))
