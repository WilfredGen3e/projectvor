"""Het leerbudget: verschil van de meter rond een taak, opgeteld over 7 dagen."""

import json
from datetime import datetime, timedelta, timezone

from vor_mcp import instellingen, leerbudget

NU = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
RESET = "2026-12-14T19:00:00Z"


def meet(staat, procent, nu=NU, reset=RESET):
    staat.mkdir(parents=True, exist_ok=True)
    (staat / "limiet.json").write_text(json.dumps({
        "bijgewerkt": nu.isoformat().replace("+00:00", "Z"),
        "vensters": [{"soort": "seven_day", "procent": procent, "reset": reset}]}))


def inst(staat, cap=5):
    return {"paden": {"staat": str(staat)}, "budget": {"leren_per_week": cap}}


def taak(staat, voor, na, naam="skill", soort="leren", nu=NU, reset=RESET):
    meet(staat, voor, nu, reset)
    leerbudget.start(staat, naam, soort, nu)
    later = nu + timedelta(minutes=10)
    meet(staat, na, later, reset)
    return leerbudget.stop(staat, later)


def test_verschil_van_de_meter_wordt_geboekt(tmp_path):
    r = taak(tmp_path, 38, 40.5)
    assert r["punten"] == 2.5 and r["soort"] == "leren"
    assert leerbudget.verbruikt(tmp_path, NU + timedelta(hours=1)) == 2.5


def test_budget_is_op_na_vijf_punten_en_komt_terug_na_zeven_dagen(tmp_path):
    taak(tmp_path, 10, 13)
    taak(tmp_path, 13, 16, nu=NU + timedelta(hours=1))
    nu = NU + timedelta(days=1)
    mag, reden = leerbudget.mag_leren(inst(tmp_path), nu)
    assert mag is False and "6 van 5" in reden
    mag, _ = leerbudget.mag_leren(inst(tmp_path), NU + timedelta(days=8))
    assert mag is True


def test_onderhoud_telt_niet_tegen_het_leerbudget_maar_staat_wel_in_het_overzicht(tmp_path):
    taak(tmp_path, 10, 20, naam="archivaris", soort="onderhoud")
    assert leerbudget.mag_leren(inst(tmp_path), NU + timedelta(hours=1))[0] is True
    assert "onderhoud (archivaris): 10 punten" in leerbudget.overzicht(inst(tmp_path), NU + timedelta(hours=1))


def test_reset_tijdens_de_taak_telt_alles_sinds_de_reset(tmp_path):
    r = taak(tmp_path, 90, 3, naam="x")
    assert r["punten"] == 0  # zelfde reset, gedaald: nooit negatief
    meet(tmp_path, 90)
    leerbudget.start(tmp_path, "y", "leren", NU)
    meet(tmp_path, 3, NU + timedelta(minutes=5), reset="2026-12-21T19:00:00Z")
    assert leerbudget.stop(tmp_path, NU + timedelta(minutes=5))["punten"] == 3


def test_kapotte_of_oude_meter_boekt_onbekend_en_blokkeert_niet(tmp_path):
    leerbudget.start(tmp_path, "z", "leren", NU)           # geen limiet.json
    r = leerbudget.stop(tmp_path, NU)
    assert r["punten"] is None
    assert leerbudget.verbruikt(tmp_path, NU) == 0
    assert leerbudget.stop(tmp_path, NU) is None            # er liep niets meer


def test_leren_per_week_in_vor_yaml_wordt_gecontroleerd():
    ok = instellingen.aanvullen({"naam": "X"})
    assert ok["budget"]["leren_per_week"] == 5
    assert not [f for f in instellingen.controleer(ok) if "leren_per_week" in f]
    ok["budget"]["leren_per_week"] = 0
    assert any("leren_per_week" in f for f in instellingen.controleer(ok))
