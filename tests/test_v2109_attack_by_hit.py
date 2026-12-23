"""v2.109: a number whose kind nobody said is an attack when a hit follows, and the roller's next number is its damage. Made-up lines and names."""
import pytest

from app.roll_finder import find_rolls


def rolls(*rows, dm=("DM",)):
    segs = [{"start": float(t), "end": t + 1.2, "speaker_id": who, "text": text, "_edit_id": str(k)} for k, (t, who, text) in enumerate(rows)]
    return [(r["speaker"], r["kind"], (r.get("own_check") or e["check"])[0] if r["kind"] == "d20" else "", r.get("total")) for e in find_rolls(segs, dm=set(dm)) for r in e["results"]]


@pytest.mark.parametrize("after", ["That'll hit.", "Well hit.", "17 hits.", "Yeah, that hits."])
def test_a_hit_said_just_after_makes_it_an_attack(after):
    assert rolls((0, "A", "Okay, my turn."), (3, "A", "12 plus 5."), (5, "DM", after))[0] == ("A", "d20", "attack", 17)


def test_the_roller_names_a_damage_die():
    assert rolls((0, "A", "12 plus 5."), (3, "A", "Okay, that's a d6."))[0] == ("A", "d20", "attack", 17)


def test_the_next_number_is_the_damage():
    got = rolls((0, "A", "12 plus 5."), (2, "DM", "That'll hit."), (4, "A", "Okay, that's a d6."), (8, "A", "Five plus three."), (10, "DM", "Eight damage?"))
    assert got[0] == ("A", "d20", "attack", 17) and ("A", "damage", "", 8) in got and not any(k == "d20" and n == 8 for _w, k, _c, n in got)


@pytest.mark.parametrize("rows", [
    [(0, "A", "12 plus 5."), (3, "DM", "Okay, you find nothing.")],                                     # nothing says what it is
    [(0, "DM", "That's a dexterity saving throw."), (3, "A", "12 plus 5."), (5, "DM", "The stones miss you.")],
    [(0, "A", "12 plus 5."), (14, "DM", "That'll hit.")],                                               # too long after
    [(0, "B", "You rolled a 12 plus 5."), (2, "DM", "That'll hit.")]])
def test_otherwise_it_stays_as_it_was(rows):
    assert not any(c in ("attack", "spell_attack") for _w, _k, c, _n in rolls(*rows))


def test_another_players_number_is_not_this_attack():
    got = rolls((0, "A", "12 plus 5."), (2, "DM", "That'll hit."), (6, "B", "I got 9."))
    assert got[0][2] == "attack" and all(c != "attack" for w, _k, c, _n in got if w == "B")


def test_two_attacks_in_a_row_stay_two():
    got = rolls((0, "A", "12 plus 5."), (2, "DM", "That'll hit."), (4, "A", "And 14 plus 5."), (6, "DM", "Hits too."))
    assert [x for x in got if x[1] == "d20"] == [("A", "d20", "attack", 17), ("A", "d20", "attack", 19)]
