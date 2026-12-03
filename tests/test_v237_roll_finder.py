from app.roll_finder import detect_check, read_results, find_rolls, expected_bonus, assess, snapshot_for, number


def seg(i, t, text, sid="SPEAKER_04"):
    return {"_edit_id": i, "start": t, "end": t + 1.5, "text": text, "speaker_id": sid}


def test_detect_checks():
    assert detect_check("Roll me a dex check.") == ("check", "DEX")
    assert detect_check("Can you two give me a perception check?") == ("skill", "Perception")
    assert detect_check("It needs to roll on dex save.") == ("save", "DEX")
    assert detect_check("Okay, roll for initiative") == ("initiative", None)
    assert detect_check("Okay, roll for attack.") == ("attack", None)
    assert detect_check("this is going to hit you") is None          # not a roll
    assert detect_check("The history of this place is long.") is None  # no roll asked


def test_read_results():
    assert read_results("17 plus 6.") == [{"kind": "d20", "die": 17, "bonus": 6, "total": 23, "nat": None, "said": "17 plus 6"}]
    assert read_results("Eight plus four.")[0]["total"] == 12
    assert read_results("That's a nat 20.")[0]["nat"] == 20
    assert read_results("I rolled a one.")[0]["total"] == 1
    assert read_results("Fourteen.")[0]["total"] == 14
    assert [r["kind"] for r in read_results("D12 plus seven.")] == ["damage"]   # not a d20 result
    assert read_results("that's three ones this evening") == []
    assert read_results("It's 0.5") == []
    assert number("twenty-one") == 21


def test_find_rolls_groups_results_after_the_ask():
    segs = [seg("a", 10, "Can you give me a stealth check?", "SPEAKER_00"), seg("b", 14, "17 plus 7"),
            seg("c", 80, "Lovely weather."), seg("d", 200, "That's a nat 20!")]
    ev = find_rolls(segs)
    assert ev[0]["check"] == ("skill", "Stealth") and [r["total"] for r in ev[0]["results"]] == [24]
    assert ev[1]["check"] == ("unknown", None) and ev[1]["results"][0]["nat"] == 20


SUMMARY = {"skills": {"Stealth": {"bonus": 7}}, "saves": {"DEX": {"bonus": 5}}, "modifiers": {"DEX": 3}, "initiative": 3}


def test_expected_and_assess():
    assert expected_bonus(SUMMARY, ("skill", "Stealth")) == 7 and expected_bonus(SUMMARY, ("save", "DEX")) == 5
    assert expected_bonus(SUMMARY, ("attack", None)) is None and expected_bonus(None, ("skill", "Stealth")) is None
    assert assess({"die": 17, "bonus": 7, "total": 24}, 7) == ""
    assert assess({"die": 17, "bonus": 6, "total": 23}, 7) == "said +6, sheet +7"
    assert "does not fit" in assess({"die": None, "bonus": None, "total": 30}, 7)
    assert assess({"die": None, "bonus": None, "total": 14}, 7) == ""
    assert assess({"nat": 20}, 7) == "Natural 20"


def test_snapshot_for_session_date():
    snaps = [{"fetched_at": "2026-11-23T10:00", "summary": {"n": 2}}, {"fetched_at": "2026-11-01T10:00", "summary": {"n": 1}}]
    s, note = snapshot_for(snaps, "2026-11-10T20:00")
    assert s["summary"]["n"] == 1 and "as of 2026-11-01" in note
    s, note = snapshot_for(snaps, "2026-10-01T20:00")
    assert s["summary"]["n"] == 1 and "after this session" in note
    assert snapshot_for([], "x") == (None, "no D&D Beyond snapshot")


def test_player_characters_saved(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("W", "D&D", "")
    db.save_player_characters(cid, {"Corin": "Wobbin Burrowfoot", "Bram": "Torvak", "": "x"})
    assert db.player_characters(cid) == {"Corin": "Wobbin Burrowfoot", "Bram": "Torvak"}
    db.close()


WOBBIN = {"skills": {}, "saves": {}, "modifiers": {}, "initiative": 3, "spells": ["Mind Sliver"],
         "spellcasting": [{"class": "Rogue", "ability": "INT", "dc": 12, "attack": 4}],
         "weapons": [{"name": "Keydagger (Dagger, +1)", "type": "Dagger", "equipped": True, "attack": 6, "dice": "1d4", "damage_bonus": 4},
                     {"name": "Dagger", "type": "Dagger", "equipped": True, "attack": 5, "dice": "1d4", "damage_bonus": 3},
                     {"name": "Shortsword", "type": "Shortsword", "equipped": True, "attack": 5, "dice": "1d6", "damage_bonus": 3}],
         "extra_damage": [{"name": "Sneak Attack", "dice": "2d6"}]}


def test_attack_uses_the_weapon_named_nearby():
    from app.roll_finder import sheet
    r = read_results("17 plus 6")[0]
    info = sheet(WOBBIN, ("attack", None), "offhand dagger, the plus one", r)
    assert set(info["options"]) == {6, 5} and assess(r, info) == ""
    r4 = read_results("17 plus 4")[0]
    assert assess(r4, info) == "said +4, sheet +6 / +5"
    assert 4 in sheet(WOBBIN, ("spell_attack", None), "", r)["options"]


def test_damage_dice_bonus_and_features():
    from app.roll_finder import sheet, read_damage
    d = read_damage("that is 1d4 plus 4 plus 2d6 sneak attack")[0]
    assert d["dice"] == [(1, 4), (2, 6)] and d["bonus"] == 4
    info = sheet(WOBBIN, ("attack", None), "my dagger", d)
    assert assess(d, info) == "includes Sneak Attack 2d6"
    bad = read_damage("1d4 plus 2")[0]
    assert assess(bad, info).startswith("said +2, sheet")
    assert read_damage("a d6")[0]["bonus"] is None
    too_much = read_damage("that's 60 damage")[0]
    assert "outside" in assess(too_much, info)


def test_dc_said_by_a_player():
    from app.roll_finder import sheet
    r = read_results("My spell save DC is 13")[0]
    assert r["kind"] == "dc" and r["total"] == 13
    assert assess(r, sheet(WOBBIN, ("dc", None), "", r)) == "said DC 13, sheet DC 12"


def test_dice_during_a_skill_check_are_ignored():
    segs = [seg("a", 10, "Roll me a dex check.", "SPEAKER_00"), seg("b", 14, "D12 plus seven.")]
    assert find_rolls(segs)[0]["results"] == []
