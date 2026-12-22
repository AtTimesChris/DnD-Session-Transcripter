"""v2.84: damage taken while down is two failed death saves (the table's rule)."""
from app.death_saves import death_saves, line, tally


def save(t, outcome="", nat=None):
    return {"kind": "roll", "check_kind": "death", "start": float(t), "character": "Mira", "outcome": outcome, "nat": nat, "total": nat}


def hit(t, n, **more):
    return dict({"kind": "taken", "start": float(t), "target": "Mira", "amount": n}, **more)


DOWN = hit(100, 14, effect="down", vs="Ogre")


def test_damage_while_down_is_two_failures_when_a_later_save_shows_they_were_down():
    f = death_saves([DOWN, hit(150, 6), save(200, "pass")])[0]
    assert (f["failures"], f["successes"], f["hits"], f["ended"]) == (2, 1, [150.0], "")
    assert tally(f) == "1 passed, 2 failed (2 from damage while down)"
    assert line(f).startswith("Mira: 1 death save (")   # a hit is not a save rolled


def test_two_failures_and_a_failed_save_is_died():
    f = death_saves([DOWN, hit(150, 6), save(200, "fail")])[0]
    assert (f["failures"], f["ended"], f["ended_at"]) == (3, "died", 200.0)
    f = death_saves([DOWN, save(120, "fail"), hit(150, 6), hit(170, 3, effect="died")])[0]
    assert (f["failures"], f["ended"]) == (3, "died")


def test_a_hit_with_nothing_after_it_or_after_healing_is_not_counted():
    f = death_saves([DOWN, save(120, "fail"), hit(150, 6)])[0]   # healed and nobody set it? then no false death
    assert (f["failures"], f["ended"], f["hits"]) == (1, "", [])
    heal = {"kind": "healing", "start": 140.0, "character": "Tov", "vs": "Mira", "total": 7}
    f = death_saves([DOWN, save(120, "fail"), heal, hit(150, 6)])[0]
    assert (f["failures"], f["ended"]) == (1, "healed")


def test_a_save_made_after_what_would_be_the_third_failure_leaves_the_hit_out():
    f = death_saves([DOWN, save(120, "fail"), hit(150, 6), save(200, "pass")])[0]
    assert (f["failures"], f["successes"], f["ended"], f["hits"]) == (1, 1, "", [])


def test_healing_or_a_save_after_a_death_made_by_the_hit_leaves_the_hit_out():
    heal = {"kind": "healing", "start": 230.0, "character": "Tov", "vs": "Mira", "total": 10}
    rows = [DOWN, hit(150, 6), save(200, "fail", nat=1)]
    assert death_saves(rows)[0]["ended"] == "died"
    f, = death_saves(rows + [heal])
    assert (f["failures"], f["hits"], f["ended"], f["by"]) == (2, [], "healed", "Tov")
    f, = death_saves(rows + [save(240, "pass")])
    assert (f["failures"], f["successes"], f["ended"]) == (2, 1, "")
    assert death_saves(rows + [dict(heal, start=9000.0)])[0]["ended"] == "died"   # much later: something else


def test_the_same_hit_said_again_counts_once_and_other_people_do_not():
    dm = {"kind": "dm_damage", "start": 155.0, "character": "Mira", "damage": 6}
    rows = [DOWN, hit(110, 14), hit(150, 6), dm, dict(hit(160, 9), twice=True), dict(hit(165, 5), target="Tov"), save(200, "pass")]
    assert death_saves(rows)[0]["hits"] == [150.0]
