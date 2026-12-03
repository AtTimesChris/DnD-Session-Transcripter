"""v2.44: damage linked to the attack before it, flags to check (repeated totals, an AC answer, nothing said before a
roll), Ignore this number, "Asked for" choices and the rows behind a summary number."""
from app.roll_finder import (find_rolls, link_damage, repeat_flags, check_choices, check_from_label, session_stats,
                             stat_rows, sheet)


def seg(i, t, text, sid="SPEAKER_01"):
    return {"_edit_id": i, "start": float(t), "end": float(t) + 2, "text": text, "speaker_id": sid}


def row(key, start, kind, who, event, total=None):
    r = {"kind": "damage", "dice": [], "total": total} if kind == "damage" else ({"kind": "d20", "total": total} if total else None)
    return {"type": "roll", "key": key, "start": start, "kind": kind, "character": who, "player": "", "event": event,
            "result": r, "outcome": ""}


def test_damage_roll_linked_to_same_characters_attack_before_it():
    atk = {"start": 1335.0, "check": ("unknown", None), "results": [{"nat": 20}]}
    other = {"start": 1340.0, "check": ("attack", None), "results": []}
    dmg = {"start": 1381.0, "check": ("damage", None), "results": []}
    late = {"start": 1600.0, "check": ("damage", None), "results": []}
    rows = [row("a", 1335, "roll", "Velmaris", atk), row("o", 1340, "roll", "Wobbin", other),
            row("d", 1381, "damage", "Velmaris", dmg, 23), row("l", 1600, "damage", "Velmaris", late, 5)]
    links = link_damage(rows)
    assert links == {1381.0: atk}           # not Wobbin's attack; not 265 s later


def test_repeat_flag_goes_on_the_counted_row_of_the_later_roll():
    e1 = {"start": 1381.0, "check": ("damage", None)}
    e2 = {"start": 1425.0, "check": ("damage", None)}
    rows = [row("x1", 1381, "damage", "Velmaris", e1, 23),
            row("y1", 1425, "damage", "Velmaris", e2, 23), row("y2", 1450, "damage", "Velmaris", e2, 18),
            row("y3", 1469, "damage", "Velmaris", e2, 21)]
    assert repeat_flags(rows) == {"y3": (1381, 23)}     # y3 (21) is what that roll adds
    rows[3]["outcome"] = "ignore"
    assert repeat_flags(rows) == {"y2": (1381, 23)}


def test_ac_answer_and_nothing_before_are_offered_not_used():
    rows = [seg(1, 0, "What is your AC?", "SPEAKER_00"), seg(2, 3, "16."),
            seg(3, 500, "Fourteen damage to the dragon.", "SPEAKER_02")]
    events = find_rolls(rows, dm={"SPEAKER_00"})
    dm = events[0]
    assert dm["check"][0] == "dm_attack" and dm["ac_answer"]["n"] == 16 and dm["ac_said"] is None
    assert events[1]["no_lead"] is True
    rows2 = [seg(1, 470, "I'm going to attack the dragon with my sword."), seg(3, 500, "Fourteen damage to the dragon.")]
    assert find_rolls(rows2)[-1].get("no_lead") is False


def test_asked_for_choices_include_every_save():
    labels = [l for l, _c in check_choices()]
    for code in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        assert f"{code} save" in labels
    assert check_from_label("CHA save") == ("save", "CHA") and check_from_label("Stealth check") == ("skill", "Stealth")
    assert check_from_label("nonsense") is None


def test_ignored_numbers_are_not_counted_and_rows_behind_a_number():
    rows = [{"kind": "damage", "character": "Velmaris", "damage": 23, "start": 1381},
            {"kind": "ignored", "character": "Velmaris", "damage": 21, "start": 1469},
            {"kind": "roll", "character": "Velmaris", "nat": 20, "nat_dice": 2, "check_kind": "attack", "outcome": "pass", "start": 1335},
            {"kind": "dm_attack", "character": "Torvak", "outcome": "pass", "start": 3600}]
    s = session_stats(rows)
    assert s["Velmaris"]["damage_dealt"] == 23 and s["Velmaris"]["nat20"] == 2 and s["Torvak"]["hit_by_dm"] == 1
    assert [r["start"] for r in stat_rows(rows, "Velmaris", "damage_dealt")] == [1381]
    assert [r["start"] for r in stat_rows(rows, "Velmaris", "hits")] == [1335]
    assert stat_rows(rows, "Torvak", "attacked")[0]["start"] == 3600


def test_sheet_takes_the_attacks_critical_hit():
    summary = {"weapons": [{"name": "Scimitar", "type": "Scimitar", "attack": 6, "dice": "1d6", "damage_bonus": 4, "equipped": True}]}
    r = {"kind": "damage", "dice": [], "bonus": None, "total": 23}
    assert sheet(summary, ("damage", None), "Twenty-three points of damage", r)["crit"] is False
    assert sheet(summary, ("damage", None), "Twenty-three points of damage", r, crit=True)["crit"] is True
