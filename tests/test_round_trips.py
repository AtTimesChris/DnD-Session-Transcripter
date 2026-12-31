"""v2.155: checks that run the program over all its choices instead of one example, for faults no script sees in the code: a roll opened and saved again
stays the same, and every box of the window reaches the roll's row (not only its note). They would have found T36 to T39. Made-up names and lines."""
import json

import pytest

from app import manual_roll as mr
from app.death_saves import death_saves
from test_v2155_phone_and_rolls import app, finder, form   # noqa: F401  (fixture and helpers)

BASE = {"edit_id": "id1", "start": 13.0, "end": 15.0, "text": "An eight.", "checked": True}
KINDS = {
    "Attack roll": dict(who="Mira", total=17, target="Grik", outcome="pass", damage=7, effect="hurt", used="Rapier", crit=True, damage_type="fire", adv="adv", extra_from="Sneak Attack", extra_damage=4, why="He stood alone"),
    mr.CONCENTRATION: dict(who="Mira", total=12, damage=30, outcome="fail"),
    "WIS save": dict(who="Mira", total=12, dc=14, outcome="fail", damage=9, half=True, cause="a trap"),
    "Perception check": dict(who="Mira", total=12, dc=14, outcome="fail", adv="dis"),
    "Death save": dict(who="Mira", total=8, after="Died"),
    "Loot": dict(who="Mira", total=8, die=20, dice=1, found="A ring"),
}


def label(name):
    """The name as the window's list has it."""
    if mr.family(mr.manual_check(name)) != "attack" or name == "Attack roll":
        return name
    pytest.skip(f"{name} is not a kind of roll here")


@pytest.mark.parametrize("name", list(KINDS))
@pytest.mark.parametrize("die", [4, 6, 8, 10, 12, 20, 100])
def test_opened_and_saved_again_it_is_the_same(app, name, die):   # noqa: F811
    a = {**BASE, "check": label(name), **KINDS[name]}
    if name == "Loot":
        a["die"] = die
    elif die != 20:
        pytest.skip("only a table has a die of its own")
    d = form(**a); once = d.values(with_note=False); d.close(); d = form(**{**BASE, **once}); twice = d.values(with_note=False); d.close()
    for k, v in KINDS[name].items():
        assert once.get(k) == (a["die"] if k == "die" else v), k
    assert once == twice and not set(once) - set(a) - {"nat", "note", "lines", "checked"}   # and nothing is saved as yours that you did not give (T36)


CHANGES = [("dm_attack", dict(who="Mira", total=16, ac=15), dict(cover="Half")), ("dm_attack", dict(who="Mira", total=16, ac=15), dict(shield=True)),
           ("dm_attack", dict(who="Mira", total=16, ac=15), dict(ac=17)), ("Death save", dict(who="Mira", total=12), dict(after="Died")), ("Death save", dict(who="Mira", total=12), dict(after="Stable")),
           ("Attack roll", dict(who="Mira", total=16), dict(effect="killed")), ("Attack roll", dict(who="Mira", total=16), dict(target="Grik")), ("Attack roll", dict(who="Mira", total=16), dict(used="Rapier")),
           ("Attack roll", dict(who="Mira", total=16), dict(damage=5)), ("WIS save", dict(who="Mira", total=12), dict(dc=14)), ("Perception check", dict(who="Mira", total=12), dict(adv="adv"))]


def shown(a):
    d = finder([("DM", "The rain falls."), ("P1", "An eight.")], {("added|1", "added"): json.dumps(a)})
    rows = [{k: v for k, v in r.items() if k not in ("note", "context")} for r in d.log_rows()]; d.close()
    return rows, death_saves(rows)


@pytest.mark.parametrize("check,first,more", CHANGES, ids=[f"{c}-{next(iter(m))}-{next(iter(m.values()))}" for c, _f, m in CHANGES])
def test_every_box_reaches_the_row(app, check, first, more):   # noqa: F811
    from app.roll_finder import DM_CHOICES
    name = next(t for t, c in DM_CHOICES if c[0] == "dm_attack") if check == "dm_attack" else label(check)
    a = {**BASE, "check": name, **first}
    assert shown(a) != shown({**a, **more})
