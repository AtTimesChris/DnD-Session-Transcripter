"""v2.120: numbers that are no d20 roll by the words beside them: called damage just after, a modifier, or the number to reach. Made-up lines."""
import pytest

from app.roll_finder import find_rolls, read_results

totals = lambda text: [r["total"] for r in read_results(text) if r["kind"] == "d20" and r.get("total") is not None]


@pytest.mark.parametrize("text", ["You need to get 16.", "You need to get 0 for 16.", "If you don't beat 16, you see nothing.", "You have to roll a 15 or higher.", "A 12 or better.", "And with a minus two to hit.",
                                  "To beat a 14 is hard."])
def test_the_number_to_reach_or_a_modifier(text):
    assert totals(text) == []


@pytest.mark.parametrize("text, n", [("I got 16.", 16), ("16 to hit.", 16), ("Fifteen.", 15), ("I had to roll again, I got 14.", 14), ("I need to roll a d20. I got 12.", 12), ("That beats it, that's 18.", 18)])
def test_a_roll_still_is(text, n):
    assert totals(text) == [n]


def results(*rows):
    segs = [{"start": float(t), "end": t + 1.0, "speaker_id": who, "text": text, "_edit_id": str(k)} for k, (t, who, text) in enumerate(rows)]
    return [(r["kind"], r["total"]) for e in find_rolls(segs, dm={"DM"}) for r in e["results"] if r.get("total") is not None]


def test_a_number_called_damage_just_after():
    ask = (0, "DM", "Give me a dex save."); assert ("d20", 9) in results(ask, (4, "DM", "Nine."), (6, "A", "Okay."))
    got = results(ask, (4, "DM", "Nine."), (6, "DM", "Nine points of cold damage.")); assert ("d20", 9) not in got and ("damage", 9) in got
    assert ("d20", 9) in results(ask, (4, "A", "Nine."), (20, "DM", "Nine points of cold damage."))   # long after: something else
    assert ("d20", 9) in results(ask, (4, "A", "Nine."), (6, "DM", "Eight points of cold damage."))


def test_the_attack_itself_is_never_its_damage():
    assert ("d20", 12) in results((0, "A", "I attack with my sword."), (2, "A", "12."), (4, "DM", "That hits."), (6, "A", "12 damage."))
