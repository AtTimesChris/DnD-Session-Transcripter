"""v2.56: contests, sound-alike skill names, a check that waits for its number, initiative said as a joke, re-rolls."""
from app import roll_eval
from app.roll_finder import (contest_outcome, contributions, detect_check, find_rolls, opposed_check, read_results,
                             reroll_rows, skill_named, skill_text)

DM = "SPEAKER_DM"


def seg(t, text, sid="SPEAKER_P1", i=None):
    return {"start": float(t), "end": float(t) + 1.5, "text": text, "speaker_id": sid, "_edit_id": i if i is not None else f"e{t}"}


def test_soundalike_skill_names():
    assert skill_text("Slight. Of. Hand.") == "sleight of hand."
    assert skill_named("Slight of hand.") == ("skill", "Sleight of Hand")
    assert skill_named("sleight-of-hand") == ("skill", "Sleight of Hand")
    assert detect_check("Roll a slight of hand check") == ("skill", "Sleight of Hand")
    assert skill_named("a slight breeze") is None


def test_opposed_check_with_the_skill_said_next():
    assert opposed_check("Okay, you need to beat his perception with a...", [(6.0, "Slight. Of. Hand.")]) == \
        (("skill", "Sleight of Hand"), "Perception")
    assert opposed_check("Roll stealth against their passive perception") == (("skill", "Stealth"), "Perception")
    assert opposed_check("Beat her insight with a deception check") == (("skill", "Deception"), "Insight")
    assert opposed_check("Beat her perception with a...", [(20.0, "Sleight of hand")]) == (None, "Perception")
    assert opposed_check("Roll perception") is None


def test_contest_found_as_one_roll_with_the_other_side():
    segs = [seg(100, "Okay, do you want to beat the guard's perception with a...", DM),
            seg(106, "Slight. Of. Hand.", "SPEAKER_P2"),
            seg(110, "There might be a roll for initiative.", "SPEAKER_P3"),
            seg(120, "That's three in a row, what are the chances?"),
            seg(150, "It's about 5% on a normal roll."),
            seg(178, "18 plus 7"),
            seg(181, "I reckon I can only beat that for 20, so", DM),
            seg(185, "She rolled a Nat One.", DM),
            seg(190, "He has no idea you swapped his sword for a set of keys.", DM)]
    events = find_rolls(segs, dm={DM})
    assert len(events) == 1   # no initiative row, no row of its own for 18 plus 7
    e = events[0]
    assert e["check"] == ("skill", "Sleight of Hand") and e["opposed"] == "Perception"
    assert [r["total"] for r in e["results"]] == [25]
    assert e["against"][-1]["nat"] == 1
    assert contest_outcome(e) == ("pass", "25 against Perception 1 (natural 1)")


def test_contest_tie_and_loss():
    e = {"opposed": "Insight", "results": [{"kind": "d20", "total": 14}], "against": [{"total": 14, "nat": None}]}
    assert contest_outcome(e)[0] == "pass"   # v2.61.1: the table's rule, if it meets it beats
    e["against"] = [{"total": 17, "nat": None}]
    assert contest_outcome(e)[0] == "fail"


def test_check_waits_for_a_sure_number_but_not_a_bare_one():
    segs = [seg(10, "Make a stealth check.", DM), seg(70, "Twelve."), seg(80, "I rolled a 15.")]
    e = [x for x in find_rolls(segs, dm={DM}) if x["check"] == ("skill", "Stealth")][0]
    assert [r["total"] for r in e["results"]] == [15]   # "Twelve." 60 s later could be anything
    segs = [seg(10, "Make a stealth check.", DM), seg(130, "I rolled a 15.")]
    e = [x for x in find_rolls(segs, dm={DM}) if x["check"] == ("skill", "Stealth")][0]
    assert e["results"] == []   # past 100 s: a roll of its own


def test_initiative_said_on_its_own_still_starts_a_fight():
    segs = [seg(10, "Okay, there's gonna be a roll for initiative, everyone.", DM)]
    assert [e["check"] for e in find_rolls(segs, dm={DM})] == [("initiative", None)]


def test_measurements_are_not_rolls():
    assert read_results("I'm seven foot tall, the wall is ten foot high.") == []


def row(key, t, nat=None, total=None, who="Mira", check=("skill", "Sleight of Hand"), note=""):
    return {"type": "roll", "key": key, "start": float(t), "kind": "roll", "check": check, "character": who, "player": "",
            "dm_attack": False, "result": {"kind": "d20", "nat": nat, "total": total}, "event": {"added_note": note}}


def test_rerolled_dice_fold_under_the_roll_kept():
    rows = [row("a", 100, nat=1), row("b", 104, nat=1), row("c", 108, nat=1), row("d", 160, total=25),
            row("e", 230, total=19, check=("skill", "Deception"))]
    segs = [seg(100, "Oh, she gets to re-roll."), seg(104, "Is it a one?"), seg(107, "Roll another one."),
            seg(140, "Roll another one."), seg(225, "Roll it again, you got lucky")]
    assert reroll_rows(rows, segs) == {"a": "d", "b": "d", "c": "d"}


def test_two_attacks_are_not_a_reroll():
    rows = [row("a", 100, total=15, check=("attack", None)), row("b", 110, total=12, check=("attack", None))]
    segs = [seg(102, "Nice. Roll again for your second attack."), seg(105, "You got lucky there.")]
    assert reroll_rows(rows, segs) == {}


def test_a_reroll_counts_only_its_natural_one():
    assert contributions({"kind": "reroll", "character": "Mira", "nat": 1}) == [("Mira", "nat1", 1)]
    assert contributions({"kind": "reroll", "character": "Mira", "nat": None, "total": 9}) == []


def test_reason_for_ignoring_goes_to_the_answers():
    rows = [{"type": "roll", "key": "k", "start": 40.0, "checked": True, "outcome": "ignore", "reason": "a joke or talk, not a real roll",
             "kind": "roll", "check": ("initiative", None), "result": None, "event": {"start": 40.0, "ask_text": "x"}}]
    a = roll_eval.answers_from_checked(rows)
    assert a["not_rolls"][0]["reason"] == "a joke or talk, not a real roll"
