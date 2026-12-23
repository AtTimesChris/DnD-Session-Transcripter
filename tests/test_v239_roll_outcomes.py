from app.roll_finder import find_rolls, detect_outcome, find_damage_taken, session_stats, roll_key


def seg(i, t, text, sid="SPEAKER_04"):
    return {"_edit_id": i, "start": t, "end": t + 1.5, "text": text, "speaker_id": sid}


def test_outcome_from_what_is_said_next():
    segs = [seg("a", 10, "Roll for attack.", "SPEAKER_00"), seg("b", 13, "17 plus 6"), seg("c", 16, "That bounces off his armour.", "SPEAKER_00")]
    e = find_rolls(segs)[0]
    assert detect_outcome(e, segs)[0] == "fail"
    segs[2] = seg("c", 16, "Yeah, that hits.", "SPEAKER_00")
    assert detect_outcome(find_rolls(segs)[0], segs)[:2] == ("pass", "Yeah, that hits.")


def test_questions_and_unrelated_lines_are_not_outcomes():
    segs = [seg("a", 10, "Give me a perception check.", "SPEAKER_00"), seg("b", 12, "Fourteen."),
            seg("c", 14, "Can you see anything?", "SPEAKER_01"), seg("d", 16, "Help? You're in a cage?", "SPEAKER_01")]
    assert detect_outcome(find_rolls(segs)[0], segs)[0] is None


def test_nat_and_damage_decide_it():
    segs = [seg("a", 10, "Roll for attack.", "SPEAKER_00"), seg("b", 12, "That's a nat 20!")]
    assert detect_outcome(find_rolls(segs)[0], segs)[0] == "pass"
    segs = [seg("a", 10, "Roll for attack.", "SPEAKER_00"), seg("b", 12, "15 plus 5"), seg("c", 15, "1d4 plus 4")]
    assert detect_outcome(find_rolls(segs)[0], segs)[0] == "pass"


def test_damage_taken_needs_the_word_damage():
    segs = [seg("a", 1, "Corin, would you like to take one?", "SPEAKER_00"),
            seg("b", 5, "You take seventeen points of damage.", "SPEAKER_00"),
            seg("c", 9, "Torvak takes 6 slashing damage.", "SPEAKER_00")]
    got = [(d["amount"], d["target"]) for d in find_damage_taken(segs, ["Torvak", "Corin"])]
    assert got == [(17, ""), (6, "Torvak")]


def test_session_stats():
    rows = [{"kind": "roll", "character": "Wobbin", "outcome": "pass", "check_kind": "attack", "nat": 20},
            {"kind": "roll", "character": "Wobbin", "outcome": "fail", "check_kind": "skill", "total": 4},
            {"kind": "roll", "character": "Wobbin", "outcome": "", "check_kind": "attack", "total": 11},
            {"kind": "damage", "character": "Wobbin", "damage": 9}, {"kind": "damage", "character": "Wobbin", "damage": None},
            {"kind": "taken", "target": "Wobbin", "amount": 4}, {"kind": "roll", "player": "Lorne", "role": "DM", "outcome": "pass"}]
    s = session_stats(rows)
    o = s["Wobbin"]
    assert (o["rolls"], o["pass"], o["fail"], o["unknown"], o["nat20"]) == (3, 1, 1, 1, 1)
    assert (o["attacks"], o["hits"], o["misses"]) == (2, 1, 0)
    assert (o["damage_dealt"], o["damage_rolls_no_total"], o["damage_taken"]) == (9, 1, 4)
    assert "Lorne" not in s


def test_overrides_and_log_saved(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    key = roll_key({"start": 12.0, "check": ("skill", "Stealth")}, 0)
    db.set_roll_override("run1", key, "outcome", "pass")
    db.set_roll_override("run1", key, "who", "Wobbin")
    assert db.roll_overrides("run1") == {(key, "outcome"): "pass", (key, "who"): "Wobbin"}
    db.set_roll_override("run1", key, "outcome", "")
    assert (key, "outcome") not in db.roll_overrides("run1")
    db.save_roll_log("run1", [{"kind": "roll", "character": "Wobbin"}])
    assert db.roll_log("run1") == [{"kind": "roll", "character": "Wobbin"}] and db.roll_log("x") == []
    db.close()
