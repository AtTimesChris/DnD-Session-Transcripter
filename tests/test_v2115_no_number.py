"""v2.115: a roll that was only asked for or talked about, with no number heard, is not counted as a roll. Made-up names."""
import pytest

from app.roll_finder import DM_ROW, session_stats


def roll(**more):
    return {"kind": "roll", "key": "k", "start": 1.0, "character": "Mira", "player": "", "role": "Player", "check_kind": "save", "outcome": "", "outcome_source": "guessed", "total": None, "nat": None,
            "die": None, "text": "Do I need to do a wisdom save?", **more}


def of(*rows, who="Mira"):
    s = session_stats(list(rows)).get(who) or {}; return s.get("rolls") or 0, s.get("no_number") or 0


@pytest.mark.parametrize("more", [{"total": 12}, {"nat": 20}, {"die": 9}, {"checked": True, "outcome": "pass"}, {"outcome": "pass", "outcome_source": "you"}, {"check_kind": "attack", "outcome": "pass"}])
def test_a_roll_as_far_as_anybody_can_tell(more):
    assert of(roll(**more)) == (1, 0)


@pytest.mark.parametrize("more", [{}, {"checked": True}, {"outcome": "pass"}, {"check_kind": "attack"}, {"check_kind": "initiative", "outcome": "fail"}])
def test_only_asked_for_or_talked_about(more):
    assert of(roll(**more)) == (0, 1)


def test_how_much_damage_is_nothing_at_all_and_the_dm_has_the_column_too():
    assert of(roll(check_kind="damage", text="How much damage?")) == (0, 0) and of(roll(role="DM"), who=DM_ROW) == (0, 1)


def test_the_parts_still_add_up():
    rows = [roll(), roll(total=9), roll(total=15, outcome="pass"), roll(checked=True), roll(checked=True, outcome="pass"), roll(nat=1, outcome="fail")]; s = session_stats(rows)["Mira"]
    assert s["rolls"] == s["pass"] + s["fail"] + s["unknown"] == 4 and s["no_number"] == 2   # v2.121: a tick alone makes no roll


def test_the_summary_has_the_column():
    from app.roll_finder_dialog import stat_columns
    stats = session_stats([roll()]); assert ("no_number", "Asked,\nno number") in stat_columns(stats, "Rolls", True)
