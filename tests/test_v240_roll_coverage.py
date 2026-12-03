from app.roll_finder import (find_rolls, unasked_roll, detect_check, named, dm_attack_check, ac_outcome, session_stats,
                             check_label, detect_outcome)


def seg(i, start, text, speaker="SPEAKER_01"):
    return {"_edit_id": i, "start": start, "end": start + 2, "text": text, "speaker_id": speaker}


def test_unasked_rolls_and_measurements():
    assert unasked_roll("17 plus 6.") == ("unknown", None)
    assert unasked_roll("I rolled a one. Sorry, everyone.") == ("unknown", None)
    assert unasked_roll("D12 plus seven.") == ("damage", None)
    assert unasked_roll("Fourteen damage to the dragon.") == ("damage", None)
    assert unasked_roll("It's about five foot tall, five foot across.") is None
    assert unasked_roll("That's four hours of travel.") is None
    assert unasked_roll("You take one piercing damage.") is None    # damage taken is listed separately
    assert unasked_roll("Roll a d4.") is None


def test_saves_said_loosely():
    assert detect_check("It's a constitution saving.") == ("save", "CON")
    assert detect_check("Please fail your save.") == ("save", None)
    assert check_label(("save", None)) == "Saving throw"
    assert detect_check("I can keep a little of his health.") is None


def test_names_and_dm_attacks():
    people = {"Nessa": "Bryony", "Bryony": "Bryony", "Wobbin": "Wobbin Burrowfoot"}
    assert named("Nessa got 21.", people) == "Bryony"
    assert named("Lovely weather.", people) == ""
    dm = {"SPEAKER_00"}
    assert dm_attack_check("Does a 15 hit?", "SPEAKER_00", dm) == ("dm_attack", None)
    assert dm_attack_check("This is going to hit you.", "SPEAKER_00", dm) == ("dm_attack", None)
    assert dm_attack_check("Does it get my AC?", "SPEAKER_03", dm) == ("dm_attack", None)
    assert dm_attack_check("Does that hit?", "SPEAKER_03", dm) == ("attack", None)
    assert ac_outcome(15, 16) == "fail" and ac_outcome(16, 16) == "pass" and ac_outcome(None, 16) is None


def test_dm_attack_row_target_and_hit():
    segs = [seg(1, 10, "The goblin swings. Does a 17 hit Wobbin?", "SPEAKER_00"), seg(2, 13, "Yes, my AC is 16.", "SPEAKER_04"),
            seg(3, 15, "It hits. You take 5 slashing damage.", "SPEAKER_00")]
    e = find_rolls(segs, people={"Wobbin": "Wobbin Burrowfoot"}, dm={"SPEAKER_00"})[0]
    assert e["check"] == ("dm_attack", None) and e["target"] == "Wobbin Burrowfoot" and e["ac_said"] == 16
    assert [r["total"] for r in e["results"] if r["kind"] == "d20"] == [17]
    assert detect_outcome(e, segs)[0] == "pass"
    e2 = find_rolls(segs[:2], people={}, dm={"SPEAKER_00"})[0]
    assert e2["target_sid"] == "SPEAKER_04"          # the first player to answer


def test_late_damage_total_goes_to_the_roller():
    segs = [seg(1, 10, "Okay, that is 1d4 plus 4 plus 2d6 sneak attack.", "SPEAKER_04"), seg(2, 20, "Lovely."),
            seg(3, 30, "14.", "SPEAKER_00")]
    e = find_rolls(segs, dm={"SPEAKER_00"})[0]
    assert e["check"] == ("damage", None)
    last = e["results"][-1]
    assert last["kind"] == "damage" and last["total"] == 14 and last["speaker"] == "SPEAKER_04" and last["said_by"] == "SPEAKER_00"


def test_roll_said_after_damage_talk_is_its_own_row():
    segs = [seg(1, 10, "Smashed for 38 points of damage.", "SPEAKER_00"), seg(2, 25, "17 plus 6.", "SPEAKER_02")]
    ev = find_rolls(segs, dm={"SPEAKER_00"})
    assert [e["check"][0] for e in ev] == ["damage", "unknown"]


def test_damage_said_about_someone_else_is_flagged():
    segs = [seg(1, 10, "And then you're doing 21 damage to the dragon?", "SPEAKER_01")]
    assert find_rolls(segs)[0]["results"][0]["about_other"] is True


def test_stats_no_roll_and_dm_attacks():
    rows = [{"kind": "cancelled", "check_kind": "skill", "character": "Velmaris", "reason": "not called"},
            {"kind": "dm_attack", "character": "Wobbin", "outcome": "pass", "role": ""},
            {"kind": "dm_attack", "character": "Wobbin", "outcome": "fail", "role": ""},
            {"kind": "dm_attack_repeat", "character": "Wobbin", "outcome": "pass", "role": ""},
            {"kind": "dm_damage", "character": "Wobbin", "damage": 5, "role": ""}]
    s = session_stats(rows)
    assert s["Velmaris"]["no_roll"] == 1 and s["Velmaris"]["rolls"] == 0
    assert (s["Wobbin"]["attacked"], s["Wobbin"]["hit_by_dm"], s["Wobbin"]["missed_by_dm"], s["Wobbin"]["damage_dealt"]) == (2, 1, 1, 0)
