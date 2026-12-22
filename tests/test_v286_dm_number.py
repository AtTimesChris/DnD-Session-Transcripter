"""v2.86: the DM's attack number inside a sentence, when a player answers that it hits; the score's short stretches (made-up lines)."""
from app import roll_finder as rf
from app.roll_eval import score


def lines(*rows):
    return [{"_edit_id": str(n), "start": t, "end": t + 1.2, "speaker_id": who, "text": text} for n, (t, who, text) in enumerate(rows)]


def found(*rows):
    return [(e["start"], e["check"][0], [r["total"] for r in e["results"]]) for e in rf.find_rolls(lines(*rows), dm={"DM"})]


def test_a_number_in_a_sentence_that_a_player_says_hits():
    for said in ("That one is a... 15.", "That one is a 15.", "It's a... 15."):
        assert found((1, "DM", "He goes for his second swing."), (6, "DM", said), (10, "P1", "Yeah, it hits.")) == [(6, "dm_attack", [15])], said


def test_the_second_swing_after_the_damage_of_the_first():
    first = [(1, "DM", "It bites you, does a 17 hit?"), (4, "P1", "Yeah, it hits."), (8, "DM", "You take 13 damage.")]
    rows = found(*first, (40, "DM", "He goes for his second swing."), (44, "DM", "That one is a... 15."), (48, "P1", "Yeah, it hits."))
    assert (44, "dm_attack", [15]) in rows
    assert (44, "dm_attack", [15]) not in found(*first, (44, "DM", "That one is a... 15."), (48, "P1", "Okay."))


def test_without_that_answer_it_stays_out():
    assert found((1, "DM", "He goes for his second swing."), (6, "DM", "That one is a... 15."), (10, "P1", "I like that one.")) == []
    assert found((1, "DM", "There are three doors."), (6, "DM", "That one is number 15."), (30, "P1", "Yeah, it hits.")) == []


def test_a_row_that_starts_just_before_a_short_stretch_is_the_answer():
    answers = [{"t": 101.0, "who": "Robin", "kind": "attack", "total": 10}]
    row = {"type": "roll", "start": 97.4, "kind": "attack", "check": ("attack", None), "player": "Robin", "result": {"total": 10, "said": "Ten"}}
    other = {**row, "start": 96.5, "result": {"total": 22, "said": "22"}}
    c = score(answers, [other, row], 100.0, 102.0)["counts"]
    assert (c["found"], c["missed"], c["not a roll"], c["rows"]) == (1, 0, 0, 1)
