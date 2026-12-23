"""v2.113: two people say the same number: the DM's echo or two rolls. Made-up names and lines."""
import pytest

from app.roll_finder import read_damage, repeat_rows, session_stats
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)


def row(key, start, who, total, text, kind="roll", check="initiative", **more):
    return {"type": "roll", "key": key, "start": float(start), "kind": kind, "check": (check, None), "character": who, "player": "", "outcome": "", "manual": False,
            "result": {"kind": "damage" if kind == "damage" else "d20", "total": total, "die": None, "bonus": None, "nat": None, "dice": [], "speaker": who, "text": text}, **more}


is_dm = lambda x: x["character"] == "Robin"
counted = lambda *rows: [x["key"] for x in rows if x["key"] not in repeat_rows(list(rows), is_dm)[1]]


def test_of_the_dm_and_a_player_the_player_counts():
    a, b = row("a", 10, "Robin", 10, "That's 10 damage please.", "damage", "damage"), row("b", 12, "Mira", 10, "That's 10 damage.", "damage", "damage")
    assert counted(a, b) == ["b"] and counted(row("b", 9, "Mira", 10, "10 damage.", "damage", "damage"), a) == ["b"]
    assert counted(a, dict(b, outcome="ignore")) == ["a"]                       # you set the player's to Ignore
    assert counted(a, dict(b, character="Speaker 04")) == ["a"]                 # nobody known said it
    third = row("c", 14, "Robin", 10, "Ten damage.", "damage", "damage"); assert counted(a, b, third) == ["b"]


@pytest.mark.parametrize("check, text, rolls", [
    ("initiative", "17.", 2), ("save", "Seventeen.", 2), ("skill", "17", 2), ("check", "Uh, 17.", 2), ("initiative", "17?", 1), ("initiative", "She rolled a 17!", 1),
    ("initiative", "It's a 17.", 1), ("attack", "17.", 1), ("unknown", "17.", 1), ("attack", "I got a 17.", 2), ("unknown", "No, because I rolled 17.", 2), ("initiative", "You got 17.", 1)])
def test_two_players_with_the_same_number(check, text, rolls):
    assert len(counted(row("a", 10, "Mira", 17, "17.", check=check), row("b", 13, "Tov", 17, text, check=check))) == rolls


def test_the_dms_own_roll_and_a_players_own():
    assert counted(row("a", 10, "Robin", 10, "I rolled a 10."), row("b", 25, "Mira", 10, "I got a 10.")) == ["a", "b"]
    assert counted(row("a", 10, "Mira", 17, "17."), row("b", 12, "Robin", 17, "17.")) == ["a"]   # the DM says it back


def test_less_than_a_number_is_not_damage():
    assert read_damage("Just don't do less than 3 damage.") == [] and read_damage("That did more than 10 damage") == [] and read_damage("That's 3 damage.")[0]["total"] == 3


@pytest.mark.parametrize("yours", [False, True])
def test_in_the_summary_and_when_you_set_the_dm_yourself(app, yours):   # noqa: F811
    segs = [seg(0, "s1", "I attack the goblin with my sword."), seg(2, "s1", "15 plus 5, 20."), seg(4, DM, "That hits. That's 10 damage please."), seg(6, "s1", "That's 10 damage.")]
    d = _dialog(segs); rows = [x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "damage"]; mine = [x for x in rows if x["sid"] == DM]
    if yours and mine:
        d.close(); d = _dialog(segs, {(mine[0]["key"], "who"): "Dungeon Master"})
    total = sum(v.get("damage_dealt") or 0 for w, v in session_stats(d.log_rows()).items()); d.close(); assert total == 10
