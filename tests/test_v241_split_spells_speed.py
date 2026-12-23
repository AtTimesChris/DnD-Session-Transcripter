import json, importlib
from app.markup_split import has_markup, parse_markup, resolve, split_by_parts
from app.roll_finder import (spell_cast, critical_said, detect_advantage, sheet, assess, find_rolls, read_results,
                             session_stats)
from app import name_review


def test_parse_and_resolve_markup():
    text = "{Lorne} Okay, oh my word! | {Corin} Yay! | {Teo} Let's go. | {lorne} 8d8? | Level 2."
    parts = parse_markup(text)
    assert parts == [("Lorne", "Okay, oh my word!"), ("Corin", "Yay!"), ("Teo", "Let's go."), ("lorne", "8d8?"), (None, "Level 2.")]
    sids, unknown = resolve(parts, {"lorne": "S0", "corin": "S4", "teo": "S1"})
    assert sids == ["S0", "S4", "S1", "S0", None] and unknown == []
    assert resolve([("Lucas", "x")], {"lorne": "S0"})[1] == ["Lucas"]
    assert not has_markup("Just a line.") and parse_markup("Just a line.") is None
    assert has_markup("{Teo} Level 2.") and parse_markup("{Teo} Level 2.") == [("Teo", "Level 2.")]


def test_split_by_parts_times():
    seg = {"_edit_id": "a", "start": 10.0, "end": 20.0, "text": "aaaa bbbb cccc dddd", "speaker_id": "S0", "words": []}
    out = split_by_parts(seg, ["aaaa bbbb", "cccc", "dddd"])
    assert [p["text"] for p in out] == ["aaaa bbbb", "cccc", "dddd"]
    assert out[0]["start"] == 10.0 and out[-1]["end"] == 20.0
    assert all(a["end"] == b["start"] for a, b in zip(out, out[1:])) and out[0]["_edit_id"] == "a"
    words = [{"word": " aaaa", "start": 10, "end": 11}, {"word": " bbbb", "start": 11, "end": 12},
             {"word": " cccc", "start": 15, "end": 16}, {"word": " dddd", "start": 18, "end": 19}]
    out = split_by_parts({**seg, "words": words}, ["aaaa bbbb", "cccc dddd"])
    assert out[1]["start"] == 15.0   # from the word timings


SUMMARY = {"spells": ["Chromatic Orb", "Shield", "Magic Missile"], "extra_damage": [],
           "weapons": [{"name": "Scimitar", "type": "Scimitar", "attack": 5, "dice": "1d6", "damage_bonus": 3, "equipped": True}]}


def test_spell_damage_and_critical():
    wide = "and shoot your chromatic award. So it's 8d8. 8d8? Holy shit, you cast at level 2? Level 2."
    sp = spell_cast(SUMMARY, wide, near="So it's 8d8. you cast at level 2?")
    assert sp["names"] == ["Chromatic Orb"] and sp["level"] == 2 and sp["label"] == "spell damage (Chromatic Orb? cast at level 2)"
    assert spell_cast(SUMMARY, "I swing my scimitar", near="I swing") is None
    r = {"kind": "damage", "dice": [(8, 8)], "bonus": None, "total": None}
    info = sheet(SUMMARY, ("damage", None), "So it's 8d8. cast at level 2", r, wide=wide)
    assert assess(r, info).endswith("not compared with weapons")
    r2 = {"kind": "damage", "dice": [(2, 6)], "bonus": 3, "total": None}
    assert assess(r2, sheet(SUMMARY, ("attack", None), "Nat 20! 2d6 plus 3", r2)) == "critical hit: damage dice doubled"
    assert critical_said("that's a crit") and not critical_said("nice roll")


def test_advantage_guesses():
    assert detect_advantage({"adv_text": "I have disadvantage, I can't see it."})[0] == "dis"
    assert detect_advantage({"adv_text": "Roll with advantage. 17."})[0] == "adv"
    assert detect_advantage({"adv_text": "You no longer have advantage. 12."})[0] == ""
    assert detect_advantage({"adv_text": "Did anyone say there was any advantage to Thunderwave?"})[0] == ""
    assert detect_advantage({"adv_text": "I have advantage but also disadvantage."})[0] == "both"
    assert detect_advantage({"adv_text": "roll 2d20 and take the lower"})[0] == "dis"
    segs = [{"_edit_id": 1, "start": 0, "end": 2, "text": "I have disadvantage on this.", "speaker_id": "S1"},
            {"_edit_id": 2, "start": 3, "end": 5, "text": "Give me a stealth check.", "speaker_id": "S0"},
            {"_edit_id": 3, "start": 6, "end": 8, "text": "I've got advantage.", "speaker_id": "S2"},   # someone else
            {"_edit_id": 4, "start": 9, "end": 11, "text": "12 plus 3.", "speaker_id": "S1"}]
    e = find_rolls(segs, dm={"S0"})[0]
    assert detect_advantage(e)[0] == "dis"
    assert session_stats([{"kind": "roll", "character": "A", "adv": "dis", "outcome": "", "total": 9}])["A"]["disadvantage"] == 1


def test_number_prefilter_keeps_results():
    for t in ("17 plus 6.", "Nat twenty!", "DC thirteen", "Fourteen.", "a d6 plus two", "It's 0.5"):
        assert read_results(t) == read_results(t + " ")   # unchanged
    assert read_results("Lovely weather today.") == []


def test_name_scan_same_results_with_fast_matcher():
    rows = [{"canonical_name": "Velmaris Morrow", "aliases": "", "category": "Character", "also_known_as": ""},
            {"canonical_name": "Agdon Longscarf", "aliases": "Agden", "category": "NPC", "also_known_as": ""}]
    lower = name_review.lowercase_vocabulary(["the cat sat on the mat and then went home", "x" * 25000])
    assert lower == name_review.lowercase_vocabulary(["the cat sat on the mat and then went home", "x" * 25000])   # cached copy
    idx = name_review.NameIndex(rows, [], [], ["Corin"])
    segs = [{"_edit_id": 1, "start": 0, "text": "Then Velmariss hits Agden with a blast.", "speaker_id": "S1"}]
    out, _ = name_review.find_suggestions(segs, idx, lower)
    assert {s["heard"] for s in out} >= {"Velmariss", "Agden"}
