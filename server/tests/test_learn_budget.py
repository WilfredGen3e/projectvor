"""The learning budget: difference of the meter around a task, summed over 7 days."""

import json
from datetime import datetime, timedelta, timezone

from vor_mcp import settings, learn_budget

NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
RESET = "2026-12-14T19:00:00Z"


def measure(state, percent, now=NOW, reset=RESET):
    state.mkdir(parents=True, exist_ok=True)
    (state / "limit.json").write_text(json.dumps({
        "updated": now.isoformat().replace("+00:00", "Z"),
        "windows": [{"kind": "seven_day", "percent": percent, "reset": reset}]}))


def inst(state, cap=5):
    return {"paths": {"state": str(state)}, "budget": {"learning_per_week": cap}}


def task(state, before_, after, name="skill", kind="learning", now=NOW, reset=RESET):
    measure(state, before_, now, reset)
    learn_budget.start(state, name, kind, now)
    later = now + timedelta(minutes=10)
    measure(state, after, later, reset)
    return learn_budget.stop(state, later)


def test_difference_of_the_meter_becomes_booked(tmp_path):
    r = task(tmp_path, 38, 40.5)
    assert r["points"] == 2.5 and r["kind"] == "learning"
    assert learn_budget.consumed(tmp_path, NOW + timedelta(hours=1)) == 2.5


def test_budget_is_on_after_five_points_and_comes_back_after_seven_days(tmp_path):
    task(tmp_path, 10, 13)
    task(tmp_path, 13, 16, now=NOW + timedelta(hours=1))
    now = NOW + timedelta(days=1)
    may, reason = learn_budget.may_learning(inst(tmp_path), now)
    assert may is False and "6 of 5" in reason
    may, _ = learn_budget.may_learning(inst(tmp_path), NOW + timedelta(days=8))
    assert may is True


def test_maintenance_counts_not_against_the_learn_budget_but_state_does_in_the_overview(tmp_path):
    task(tmp_path, 10, 20, name="archivist", kind="maintenance")
    assert learn_budget.may_learning(inst(tmp_path), NOW + timedelta(hours=1))[0] is True
    assert "maintenance (archivist): 10 points" in learn_budget.overview(inst(tmp_path), NOW + timedelta(hours=1))


def test_reset_during_the_task_counts_alles_since_the_reset(tmp_path):
    r = task(tmp_path, 90, 3, name="x")
    assert r["points"] == 0  # same reset, dropped: never negative
    measure(tmp_path, 90)
    learn_budget.start(tmp_path, "y", "learning", NOW)
    measure(tmp_path, 3, NOW + timedelta(minutes=5), reset="2026-12-21T19:00:00Z")
    assert learn_budget.stop(tmp_path, NOW + timedelta(minutes=5))["points"] == 3


def test_broken_of_former_meter_books_unknown_and_blocks_not(tmp_path):
    learn_budget.start(tmp_path, "z", "learning", NOW)           # no limit.json
    r = learn_budget.stop(tmp_path, NOW)
    assert r["points"] is None
    assert learn_budget.consumed(tmp_path, NOW) == 0
    assert learn_budget.stop(tmp_path, NOW) is None            # nothing was running anymore


def test_learning_per_week_in_vor_yaml_becomes_checked():
    ok = settings.supplement({"name": "X"})
    assert ok["budget"]["learning_per_week"] == 5
    assert not [f for f in settings.check(ok) if "learning_per_week" in f]
    ok["budget"]["learning_per_week"] = 0
    assert any("learning_per_week" in f for f in settings.check(ok))
