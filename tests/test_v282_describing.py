"""v2.82 (N39): what an item or a feature does is not a roll; a real result is still read. Made-up lines only."""
import pytest

from app.roll_finder import find_rolls, read_results


@pytest.mark.parametrize("text", [
    "It's either a 1 or a nat 20.", "It can be a nat 1 or a nat 20.", "I've got my coin that flips to a natural 20.",
    "It's a ring that turns a roll into a nat 20.", "It can change the roll to a natural 1.",
    "If you roll a nat 1 it breaks.", "Whenever I roll a natural 20 I get one back.", "It counts as a natural 20."])
def test_a_description_is_not_a_roll(text):
    assert read_results(text) == []


@pytest.mark.parametrize("text,nat", [
    ("Nat 20!", 20), ("That's a natural 1.", 1), ("I rolled a nat 20.", 20), ("It flipped to a nat 20.", 20),
    ("That makes it a nat 20.", 20), ("I got a nat 20 when I hit him.", 20), ("Can I use my coin? Nat 20.", 20)])
def test_a_real_result_is_still_read(text, nat):
    assert [r["nat"] for r in read_results(text)] == [nat]


def test_a_number_on_the_same_line_is_kept():
    got = read_results("If I roll a nat 20 it doubles, but that's a 14.")
    assert [(r["total"] or r["die"]) for r in got] == [14] and not got[0]["nat"]


def test_a_description_with_no_ask_makes_no_row():
    segs = [{"_edit_id": i, "start": i * 3.0, "end": i * 3.0 + 2, "speaker_id": s, "text": t} for i, (s, t) in enumerate([
        ("p", "I've got my coin that flips."), ("p", "It's either a 1 or a nat 20."), ("d", "Nice.")])]
    assert find_rolls(segs, dm={"d"}) == []


def test_no_row_in_the_roll_finder():
    segs = [{"_edit_id": i, "start": i * 3.0, "end": i * 3.0 + 2, "speaker_id": s, "text": t} for i, (s, t) in enumerate([
        ("d", "Make a Perception check."), ("p", "I've got my coin that flips."), ("p", "It's either a 1 or a nat 20."),
        ("p", "But I'll just roll."), ("p", "That's a 14.")])]
    ev = find_rolls(segs, dm={"d"})
    numbers = [r.get("nat") or r.get("total") or r.get("die") for e in ev for r in e["results"]]
    assert 14 in numbers and 20 not in numbers and 1 not in numbers


def test_counting_movement_in_words_is_not_a_roll():
    # v2.82 (from a No roll reason): the movement rule read digits only
    from app.roll_finder import counting
    assert counting("Yep, five, ten, fifteen, twenty-five, thirty, and then I'm off.") and counting("five ten fifteen")
    assert read_results("five, ten, fifteen, twenty, and I stop.") == []
    assert not counting("I rolled a fifteen and a twenty.") and not counting("one, two, three")
    assert [r["total"] for r in read_results("That is fifteen.")] == [15]


@pytest.mark.parametrize("text,n", [("Um, it's... 13.", 13), ("Uh, 12.", 12), ("So 15.", 15), ("Six with advantage.", 6),
                                    ("13 with disadvantage", 13)])
def test_a_number_with_a_filler_word_is_read(text, n):
    assert [r["total"] for r in read_results(text)] == [n]


@pytest.mark.parametrize("text", ["okay", "It's a joke.", "So, um, two goblins.", "Uh, five feet."])
def test_fillers_alone_are_not_numbers(text):
    assert read_results(text) == []


@pytest.mark.parametrize("text,want", [("Roll a Constitution.", ("check", "CON")), ("Can you give me a strength?", ("check", "STR")),
                                       ("Do you want to roll Charisma then?", ("check", "CHA")), ("Roll a constitution save.", ("save", "CON"))])
def test_an_ability_named_alone_is_an_ask(text, want):
    from app.roll_finder import detect_check
    assert detect_check(text) == want


@pytest.mark.parametrize("text", ["I'll do Dex", "I have a good Constitution.", "I make a Constitution score of 14",
                                  "You roll dexterity and then hide.", "Your Constitution is fine."])
def test_an_ability_in_talk_is_not_an_ask(text):
    from app.roll_finder import detect_check
    assert detect_check(text) is None


def test_the_ask_after_damage_taken_wins():
    from app.roll_finder import detect_check
    assert detect_check("You take five points of fire damage, I need you to give me an acrobatics.") == ("skill", "Acrobatics")
    assert detect_check("You take 4 damage, roll damage for your hit") == ("damage", None)
    assert detect_check("Roll damage.") == ("damage", None)
