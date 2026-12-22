"""v2.91: Possible rolls also offers a short line that says a number the way a roll is said, the DM's own too (made-up lines)."""
from app.possible_rolls import _SAID_AS_A_ROLL, possible_rolls


def seg(t, text, sid="P"):
    return {"start": float(t), "end": t + 2.0, "text": text, "speaker_id": sid, "_edit_id": f"e{t}", "speaker_confirmed": False}


def test_the_forms():
    for text in ("That's a ten.", "That one is a... 15.", "Take me to 25.", "I did 9.", "You get nine.", "Oh, that's a 7 to hit.", "My role is 20", "Yeah, that's 14 damage."):
        assert _SAID_AS_A_ROLL.match(text), text
    for text in ("Four.", "22.", "That's a ten foot pole", "I got two of them", "It's 5200", "16 each one.", "That's it."):
        assert not _SAID_AS_A_ROLL.match(text), text


def test_offered_with_talk_of_rolls_around_it_and_the_dm_s_own_too():
    talk = [seg(100, "He swings at you with advantage.", "DM"), seg(104, "That one is a... 15.", "DM"), seg(300, "We walk on."), seg(400, "That's a ten.")]
    got = possible_rolls(talk, dm={"DM"})
    assert [(c["number"], c["speaker_id"]) for c in got] == [(15, "DM")] and "said the way a roll is said" in got[0]["why"]   # the ten: nobody talks of rolls there
    assert possible_rolls(talk, dm={"DM"}, dismissed={got[0]["key"]}) == []
    assert possible_rolls(talk + [seg(108, "15 to hit.")], taken_starts=[108.0], dm={"DM"}) == []   # that number is a row already
    assert possible_rolls([seg(1, "Roll it."), seg(3, "That's a two.", "DM")], dm={"DM"}) == []       # under 3: "that's a one" is mostly talk


def test_first_among_the_numbers_after_an_ask():
    lines = [seg(10, "Give me a perception check.", "DM"), seg(12, "There were 12 of those then."), seg(14, "I got 11.")]
    assert [c["number"] for c in possible_rolls(lines, dm={"DM"})][0] == 11
