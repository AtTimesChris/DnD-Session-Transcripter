"""v2.112: damage taken: a hit of the DM counts in Stats too, a hit said twice counts once, and one line is dealt or taken, not both. Made-up names."""
import pytest

from app.roll_finder import combat_log, session_stats, settle_damage
from app.stats_more import dm_targets
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)


def hit(t, who, n, text="Nine damage.", **more):
    return {"kind": "dm_damage", "key": f"d{t}", "start": float(t), "character": who, "player": "", "damage": n, "text": text, **more}


def taken(t, who, n, text, by_dm=True):
    return {"kind": "taken", "key": f"t{t}", "start": float(t), "target": who, "amount": n, "text": text, "by_dm": by_dm}


def dealt(t, who, n, text):
    return {"kind": "damage", "key": f"p{t}", "start": float(t), "character": who, "player": "", "damage": n, "text": text}


def figures(rows, **more):
    rows = settle_damage(rows, {"DM", "Robin"}, **more); s = session_stats(rows)
    get = lambda key: {w: v[key] for w, v in s.items() if v.get(key)}
    log = {}
    for (who, _src), n in combat_log(rows)["damage_from"].items(): log[who] = log.get(who, 0) + n
    assert log == get("damage_taken") == {w: n for w, _a, _h, n in dm_targets(rows) if n and w != "(not set)"}   # Stats, Combat and More stats say the same
    return get("damage_dealt"), get("damage_taken")


def test_the_dms_hit_is_damage_taken_and_said_again_it_is_one():
    assert figures([hit(10, "Mira", 9, "Six. Nine damage."), hit(12, "Mira", 9, "Yeah, nine damage."), hit(15, "Mira", 9, "Whoosh! Nine damage.")]) == ({}, {"Mira": 9})
    assert figures([hit(10, "Mira", 9), hit(60, "Mira", 9), hit(12, "Tov", 9), hit(14, "Mira", 4)]) == ({}, {"Mira": 22, "Tov": 9})
    assert figures([hit(10, "Mira", 9), hit(14, "Mira", 9, "And another nine damage.")]) == ({}, {"Mira": 18})
    assert figures([hit(10, "Robin", 4), hit(11, "", 5)]) == ({}, {})   # nobody set: the DM's name is no person who is hit


def test_the_same_line_read_twice_is_one_hit():
    assert figures([hit(10, "Mira", 1, "you take one piercing damage"), taken(10, "Mira", 1, "you take one piercing damage")]) == ({}, {"Mira": 1})
    assert figures([hit(10, "Mira", 2, "You took two damage."), taken(10, "", 2, "You took two damage.")]) == ({}, {"Mira": 2})


@pytest.mark.parametrize("text", ["Mira you take 13 points of fire damage?", "You're taking 13 damage.", "Take 13 damage.", "Okay, take 13 damage.", "I took 13 damage.", "Mira takes 13 damage."])
def test_told_to_the_one_hit_it_is_only_taken(text):
    assert figures([dealt(10, "Mira", 13, text), taken(10, "Mira", 13, text)]) == ({}, {"Mira": 13})


@pytest.mark.parametrize("text", ["it takes two damage and is slower", "The one that fails taking two damage.", "They take 2 damage."])
def test_said_by_a_player_of_something_else_it_is_only_dealt(text):
    assert figures([dealt(10, "Mira", 2, text), taken(10, "Mira", 2, text, by_dm=False)]) == ({"Mira": 2}, {})


def test_what_you_set_yourself_stays():
    rows = [dealt(10, "Mira", 2, "You take 2 damage."), taken(10, "Mira", 2, "it takes 2 damage", by_dm=False)]
    assert figures(rows, chosen={"p10", "t10"}) == ({"Mira": 2}, {"Mira": 2})


def test_from_the_lines_to_the_summary(app):   # noqa: F811
    d = _dialog([seg(0, DM, "The goblin attacks you, Mira. Does a 19 hit?"), seg(3, "s1", "Yes."), seg(5, DM, "Nine damage."), seg(8, DM, "Yeah, nine damage.")])
    rows = d.log_rows(); d.close(); assert sum(v.get("damage_taken") or 0 for v in session_stats(rows).values()) == 9, [(r["kind"], r.get("damage"), r["character"]) for r in rows]
