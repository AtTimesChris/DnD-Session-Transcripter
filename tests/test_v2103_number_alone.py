"""v2.103: Possible rolls also offers a line that is only a number of 11 to 30, soon after talk of rolls (made-up lines)."""
import pytest

from app.possible_rolls import possible_rolls


def lines(*rows):
    return [{"start": float(t), "end": t + 1.0, "speaker_id": who, "text": text, "_edit_id": str(k)} for k, (t, who, text) in enumerate(rows)]


def found(*rows, **more):
    return [(c["start"], c["number"], c["why"]) for c in possible_rolls(lines(*rows), dm={"DM"}, **more)]


WHY = "a number alone, soon after talk of rolls"


@pytest.mark.parametrize("who", ["P", "DM"])
@pytest.mark.parametrize("said, n", [("22.", 22), ("Okay, 14.", 14), ("Nineteen!", 19), ("17?", 17)])
def test_it_is_offered_whoever_says_it(who, said, n):
    assert found((10, "P", "That was with advantage."), (20, who, said)) == [(20.0, n, WHY)]


@pytest.mark.parametrize("said", ["Ten.", "Four.", "31.", "Twenty people.", "22 of them went in", "Okay."])
def test_not_a_small_number_nor_more_than_a_number(said):
    assert found((10, "P", "That was with advantage."), (20, "P", said)) == []


def test_only_soon_after_the_talk():
    assert found((10, "P", "That was with advantage."), (45, "P", "22.")) == [] and found((20, "P", "22."), (22, "P", "That was with advantage.")) == []


def test_said_twice_is_one_row_and_a_taken_number_none():
    talk = (10, "P", "That was with advantage.")
    assert [f[0] for f in found(talk, (20, "P", "Fourteen."), (21, "DM", "Fourteen."), (23, "P", "Sixteen."))] == [20.0, 23.0]
    assert found(talk, (18, "P", "So 22 it is"), (20, "P", "22."), taken_starts=[18.0]) == []


def test_after_an_ask_it_stays_what_it_was_and_ranks_higher():
    rows = possible_rolls(lines((10, "DM", "Roll me a stealth check."), (14, "P", "18."), (60, "P", "I have advantage."), (75, "P", "21.")), dm={"DM"})
    assert [r["number"] for r in rows] == [18, 21] and rows[0]["why"].startswith("after an ask") and WHY not in rows[0]["why"] and rows[0]["probably"] == "Stealth check"


def test_dismissed_stays_dismissed():
    assert found((10, "P", "That was with advantage."), (20, "P", "22."), dismissed=["possible|20.0"]) == []
