"""v2.103.1: two faults of "a number alone" in Possible rolls, found by a review (made-up lines)."""
from app.possible_rolls import possible_rolls
from test_v2103_number_alone import WHY, lines

TALK = (10, "P", "That was with advantage.")


def test_the_dm_does_not_confirm_their_own_number():
    rows = possible_rolls(lines(TALK, (20, "DM", "Fourteen."), (22, "DM", "Fourteen."), (24, "P", "Sixteen.")), dm={"DM"})
    assert [(r["number"], r["back"], r["why"]) for r in rows] == [(14, False, WHY), (16, False, WHY)]
    assert possible_rolls(lines(TALK, (20, "P", "Fourteen."), (22, "DM", "Fourteen.")), dm={"DM"})[0]["back"]   # a player's number: as before


def test_the_twin_of_a_dismissed_row_does_not_take_its_place():
    twins = lines(TALK, (20, "P", "Fourteen."), (21, "DM", "Fourteen."), (24, "P", "Sixteen."))
    assert [r["number"] for r in possible_rolls(twins, dm={"DM"}, dismissed=["possible|20.0"])] == [16]
    asked = lines((10, "DM", "Roll me a stealth check."), (14, "P", "18."), (15, "DM", "18."))
    assert possible_rolls(asked, dm={"DM"}, dismissed=["possible|14.0"]) == []
