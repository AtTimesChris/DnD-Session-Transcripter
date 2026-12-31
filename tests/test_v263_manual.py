"""v2.63: the whole roll added by hand (lines, Loot, types of your own, attack and check fields, damage of an earlier
attack), a row the finder already has on the line, old lines in a re-transcribed stretch, progress. Made-up names only."""
import json

import pytest

from app.manual_roll import (assign_selected, compose_note, damage_said, event_from_manual, manual_check, outcome_from_numbers,
                             presets, type_names)
from app.range_merge import NEW_ALL, REMOVE, apply_choices, build_slots, can_remove, leftover_ids

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def seg(t, sid, text, end=None, reviewed=False, i=None):
    return {"start": float(t), "end": float(end if end is not None else t + 2.0), "speaker_id": sid, "text": text,
            "_edit_id": i or f"e{t}", "speaker_confirmed": reviewed}


def _dialog(segs, overrides=None):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    overrides = {} if overrides is None else overrides
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={DM}), "segments": segs, "taken": find_damage_taken(segs, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin", "s2": "Sam"}.get(sid, sid),
        role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ({"s1": "Mira", "s2": "Tov"}.get(sid, ""), {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira", "Tov"], targets=lambda: ["Grik the Goblin", "Guard Captain"],
        speakers=lambda: [("s0", "Pat"), ("s1", "Robin"), ("s2", "Sam")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


LOOT = [seg(10, DM, "Somebody roll me a d100 for the chest."), seg(24, "s1", "I got 73."), seg(43, DM, "You find thirty gold and a ring.")]


def _loot_json():
    return {"check": "Loot", "total": 73, "who": "Mira", "die": 100, "found": "30 gold and a ring", "checked": True,
            "lines": {"ask": "e10", "roll": "e24", "result": "e43"}, "start": 24.0, "end": 26.0, "edit_id": "e24",
            "text": "I got 73."}


# ---- Qt-free ---------------------------------------------------------------------------------------------------------

def test_selected_lines_fill_the_slots_in_time_order():
    assert assign_selected(["a"]) == {"roll": "a"}
    assert assign_selected(["a", "b", "c"]) == {"ask": "a", "roll": "b", "result": "c"}
    assert assign_selected(["a", "b", "c", "d", "e"]) == {"ask": "a", "roll": "b", "damage": ["c", "d"], "result": "e"}


def test_loot_and_types_of_your_own():
    from app import roll_finder
    assert "Loot" in type_names() and type_names(["Wild magic"])[-1] == "Wild magic"
    assert manual_check("Loot") == ("loot", None) and manual_check("Wild magic") == ("other", "Wild magic")
    roll_finder.EXTRA_TYPES[:] = ["Wild magic"]
    try:
        assert roll_finder.check_from_label("Wild magic") == ("other", "Wild magic")   # offered in Asked for too
        assert roll_finder.check_label(("other", "Wild magic")) == "Wild magic"
    finally:
        roll_finder.EXTRA_TYPES[:] = []


def test_a_loot_roll_from_its_three_lines():
    e = event_from_manual(_loot_json(), "added|1", LOOT)
    assert e["check"] == ("loot", None) and e["edit_id"] == "e10" and e["asked_by"] == DM and not e["unasked"]
    r = e["results"][0]
    assert r["kind"] == "other" and r["die_size"] == 100 and r["total"] == 73 and r["edit_id"] == "e24"
    assert e["result_eid"] == "e43" and "found: 30 gold and a ring" in e["added_note"]


def test_pass_or_fail_from_the_numbers_if_it_meets_it_beats():
    assert outcome_from_numbers({"total": 15, "dc": 15}) == "pass"
    assert outcome_from_numbers({"total": 14, "against": [{"total": 12}, {"total": 15}]}) == "fail"
    p = presets({"total": 15, "against": [{"total": 15, "by": "Guard Captain"}], "target": "", "lines": {"intent": "x"}})
    assert p["first"]["outcome"] == "pass" and p["first"]["intent"] == "x" and p["against"] == [{"target": "Guard Captain"}]


# ---- the roll finder ---------------------------------------------------------------------------------------------------

def test_a_loot_roll_you_added_is_a_folder_and_not_a_d20_stat(app):
    ov = {("added|1", "added"): json.dumps(_loot_json())}
    d = _dialog(LOOT, ov)
    head = next(x for x in d.all_rows if x.get("role") == "check")
    kids = [x for x in d.all_rows if x.get("scene") == head["key"] and x is not head]
    roles = {x.get("role") for x in kids if x["type"] == "line"}
    assert {"ask", "result"} <= roles and head["read"] == "1d100 73"
    row = next(x for x in kids if x["type"] == "roll")
    assert row["kind"] == "other" and row["checked"] and row["character"] == "Mira"
    logged = [r for r in d.log_rows() if r["key"] == row["key"]]
    assert logged[0]["kind"] == "other" and logged[0]["check"] == "Loot"
    d.close()


ATTACK = [seg(10, DM, "Robin, the goblin is right in front of you."), seg(14, "s1", "I booming blade him."),
          seg(17, "s1", "Off mic it was nineteen."), seg(21, DM, "That hits."), seg(25, "s1", "Seven thunder damage."),
          seg(29, DM, "And he drops.")]


def test_an_attack_you_added_carries_target_damage_and_result(app):
    a = {"check": "Attack roll", "total": 19, "who": "Mira", "target": "Grik the Goblin", "used": "Booming Blade",
         "outcome": "pass", "damage": 7, "effect": "killed",
         "lines": {"intent": "e14", "roll": "e17", "damage": ["e25"], "result": "e29"},
         "start": 17.0, "end": 19.0, "edit_id": "e17", "text": "Off mic it was nineteen."}
    d = _dialog(ATTACK, {("added|1", "added"): json.dumps(a)})
    head = next(x for x in d.all_rows if x.get("attack") and x["event"].get("added_key"))
    assert head["folder_vs"] == "Grik the Goblin" and head["read"].splitlines() == ["1d20 19", "damage 7"]
    dmg = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "damage" and x["event"].get("added_key"))
    assert dmg["effect"] == "killed" and dmg["edit_id"] == "e25" and dmg["vs"] == "Grik the Goblin"
    logged = {r["key"]: r for r in d.log_rows()}
    assert logged[dmg["key"]]["kind"] == "damage"   # yours counts; the finder's own row on that line is the repeat
    d.close()


def test_damage_of_an_earlier_attack_goes_in_its_folder(app):
    first = {"check": "Attack roll", "total": 19, "who": "Mira", "lines": {"roll": "e17"}, "start": 17.0, "end": 19.0,
             "edit_id": "e17", "text": "Off mic it was nineteen."}
    ov = {("added|1", "added"): json.dumps(first)}
    d = _dialog(ATTACK, ov)
    atk = next(x for x in d.all_rows if x.get("attack"))
    later = {"check": "Damage", "total": 9, "who": "Mira", "link_to": atk["event"]["start"], "lines": {"roll": "e29"},
             "start": 29.0, "end": 31.0, "edit_id": "e29", "text": "And he drops."}
    ov[("added|2", "added")] = json.dumps(later)
    d._reload()
    atk = next(x for x in d.all_rows if x.get("attack"))
    dmg = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "damage")
    assert dmg["scene"] == atk["key"] and "damage 9" in atk["read"]
    d.close()


def test_a_row_already_found_on_the_line_can_be_filled_in(app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18.")]
    ov = {}
    d = _dialog(segs, ov)
    found = next(x for x in d.all_rows if x["type"] == "roll" and x.get("result"))
    seen = {}

    class Fake:
        def __init__(self, *a, existing=None, **k): seen["existing"] = existing
        def exec(self): return QDialog.Accepted
        def values(self): return {"check": "Stealth check", "total": 18, "who": "Mira", "adv": "adv", "outcome": "pass", "lines": {}}
    monkeypatch.setattr(rfd, "AddRollDialog", Fake)
    monkeypatch.setattr(d, "_ask_found", lambda f, a: "fill")
    d.add_roll_at(found["edit_id"])
    assert seen["existing"]["total"] == 18                      # the window opens filled in from the found row
    assert not any(f == "added" for (_k, f) in ov)             # no second row
    assert ov[(found["key"], "adv")] == "adv" and ov[(found["key"], "outcome")] == "pass" and ov[(found["key"], "checked")] == "1"
    d.close()


def test_a_check_against_the_other_sides_rolls(app):
    segs = [seg(10, "s1", "I try to lift his purse."), seg(14, "s1", "Sixteen."), seg(18, DM, "He rolled a sixteen too.")]
    a = {"check": "Sleight of Hand check", "total": 16, "who": "Mira",
         "against": [{"total": 16, "adv": "dis", "by": "Guard Captain", "line": "e18"}],
         "lines": {"intent": "e10", "roll": "e14"}, "start": 14.0, "end": 16.0, "edit_id": "e14", "text": "Sixteen."}
    d = _dialog(segs, {("added|1", "added"): json.dumps(a)})
    head = next(x for x in d.all_rows if x.get("role") == "check" and x["event"].get("added_key"))
    against = [x for x in d.all_rows if x.get("against_row")]
    assert against and against[0]["vs"] == "Guard Captain" and against[0]["adv"] == "dis"
    main = next(x for x in d.all_rows if x["key"] == head["main_key"])
    assert main["outcome"] == "pass"   # a tie: if it meets it beats
    d.close()


def test_the_add_roll_window_shows_the_fields_of_the_type(app):
    from app.roll_finder_dialog import AddRollDialog
    lines = [seg(10, DM, "Roll for loot."), seg(14, "s1", "73")]
    dlg = AddRollDialog(["Mira"], "73", "00:00:14", None, lines=lines, anchor_id="e14", targets=["Grik the Goblin"],
                        custom_types=["Wild magic"])
    dlg.kind.setCurrentText("Loot")   # v2.63.1: loot needs none of the d20, attack or check fields
    for w in (dlg.combat, dlg.check_box, dlg._rows["adv"], dlg.nat, dlg.reroll_box, dlg._slot_rows["intent"]):
        assert w.isHidden()
    assert not dlg.loot_box.isHidden() and not dlg._rows["die"].isHidden() and dlg.die.currentData() == 100   # any dice
    assert dlg.lines_form.labelForField(dlg._slot_rows["result"]).text() == "What was found (said on)"
    dlg.number.setText("73"); dlg.found.setText("a ring")   # typed, not stepped up to
    v = dlg.values()
    assert v["check"] == "Loot" and v["total"] == 73 and v["die"] == 100 and v["lines"] == {"roll": "e14"} and v["found"] == "a ring"
    dlg.kind.setCurrentText("Attack roll")
    assert dlg.combat.isHidden() is False and dlg.loot_box.isHidden() is True and not dlg.reroll_box.isHidden()
    dlg.target.setEditText("Grik the Goblin"); dlg.damage.setText("8"); dlg.effect.setCurrentIndex(dlg.effect.findData("killed"))
    v = dlg.values()
    assert v["target"] == "Grik the Goblin" and v["damage"] == 8 and v["effect"] == "killed" and "die" not in v
    dlg.kind.setCurrentText("DM attack")
    assert dlg.lines_form.labelForField(dlg._slot_rows["ask"]).text() == "Attack said on" and dlg._slot_rows["intent"].isHidden()
    dlg.kind.setCurrentText("Dragon's breath (new type)")
    assert dlg.values()["check"] == "Dragon's breath (new type)"
    dlg.close()


def test_the_dm_attack_guesses_ac_and_damage_taken(app):
    from app.roll_finder_dialog import AddRollDialog
    lines = [seg(10, DM, "It swings at you."), seg(14, DM, "That's a 23."), seg(18, DM, "You take nine damage.")]
    dlg = AddRollDialog(["Mira"], "23", "00:00:14", None, lines=lines, anchor_id="e14", ac_for=lambda who: 15 if who == "Mira" else None)
    dlg.kind.setCurrentText("DM attack"); dlg.who.setEditText("Mira")
    assert "15 from the sheet" in dlg.ac.placeholderText()
    dlg.slot["damage"].setCurrentIndex(dlg.slot["damage"].findData("e18"))
    assert dlg.values()["damage"] == 9   # taken from the damage line when not typed
    dlg.damage.setText("7")
    assert dlg.values()["damage"] == 7
    dlg.close()


def test_the_editor_line_button_adds_a_far_line(app):
    from app.roll_finder_dialog import AddRollDialog
    far = seg(900, "s1", "Way later I rolled 12.")
    dlg = AddRollDialog(["Mira"], "x", "00:00:14", None, lines=[seg(14, "s1", "x")], anchor_id="e14", editor_line=lambda: far)
    dlg._take_editor_line(dlg.slot["result"])
    assert dlg.slot["result"].currentData() == "e900" and dlg.slot["ask"].findData("e900") >= 0
    dlg.close()


def test_re_rolls_and_passive_scores(app):
    a = {"check": "Stealth check", "total": 17, "who": "Mira", "rerolls": [{"total": None, "nat": 1, "line": "e14"}],
         "lines": {"roll": "e24"}, "start": 24.0, "end": 26.0, "edit_id": "e24", "text": "I got 73."}
    p = {"check": "Passive Perception", "total": 14, "dc": 15, "who": "Tov", "lines": {"roll": "e43"},
         "start": 43.0, "end": 45.0, "edit_id": "e43", "text": "x"}
    d = _dialog([seg(10, DM, "Roll."), seg(14, "s1", "Natural one."), seg(24, "s1", "I got 17."), seg(43, DM, "Your passive?")],
                {("added|1", "added"): json.dumps(a), ("added|2", "added"): json.dumps(p)})
    rr = next(x for x in d.all_rows if x["type"] == "roll" and (x.get("result") or {}).get("rerolled"))
    kept = next(x for x in d.all_rows if x["type"] == "roll" and x["event"].get("added_key") == "added|1"
                and (x.get("result") or {}).get("total") == 17)
    assert rr["reroll"] == kept["key"] and kept["outcome"] != "reroll"
    logged = {r["key"]: r for r in d.log_rows()}
    assert logged[rr["key"]]["kind"] == "reroll"
    pas = next(x for x in d.all_rows if x["type"] == "roll" and x["check"][0] == "passive")
    assert pas["kind"] == "other" and pas["outcome"] == "fail" and logged[pas["key"]]["check"] == "Passive Perception"
    d.close()


def test_the_whole_folder_is_ticked(app):
    d = _dialog(LOOT, {("added|1", "added"): json.dumps(_loot_json())})
    head = next(x for x in d.all_rows if x.get("role") == "check")
    assert head["checked"] and all(x["checked"] for x in d.all_rows if x["type"] == "roll")
    d.close()


def test_edit_a_folder_the_finder_found_and_write_its_note(app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    import app.roll_finder_dialog as rfd
    ov = {}
    found_attack = [seg(10, DM, "Robin, you run up and get over to Grik."), seg(14, "s1", "I swing my axe at him."),
                    seg(17, "s1", "That's a 19 to hit."), seg(21, DM, "That'll hit."), seg(25, "s1", "That's 11 damage."),
                    seg(29, DM, "And he's down, he drops.")]
    d = _dialog(found_attack, ov)
    head = next(x for x in d.all_rows if x.get("attack"))
    seen = {}

    class Fake:
        def __init__(self, *a, existing=None, **k): seen["existing"] = existing
        def exec(self): return QDialog.Accepted
        def values(self):
            v = dict(seen["existing"]); v.update(effect="down", target="Grik the Goblin", note=""); v.pop("damage", None)
            v["lines"] = dict(v["lines"], result="e10")
            return v
    monkeypatch.setattr(rfd, "AddRollDialog", Fake)
    line = next(s for s in d.segments if s["_edit_id"] == "e17")
    d._add_roll(line, edit_row=head)
    assert not any(f == "added" for (_k, f) in ov)   # saved as the finder's rows' choices
    main = next(x for x in d.all_rows if x["key"] == head["main_key"])
    assert ov[(main["key0"], "result_line")] == "e10" and ov[(main["key0"], "target")] == "Grik the Goblin"
    assert any(f == "effect" and v == "down" for (_k, f), v in ov.items())
    head = next(x for x in d.all_rows if x.get("attack"))
    d._write_note_for(head)
    assert "attacks Grik the Goblin" in ov[(main["key0"], "note")]
    d.close()


def test_scoring_leaves_rolls_you_added_out_of_what_was_found(app):
    from app.roll_eval import finder_rows
    d = _dialog(LOOT, {("added|1", "added"): json.dumps(_loot_json())})
    assert not any(x["event"].get("added_key") for x in finder_rows(d.all_rows))
    d.close()


def test_progress_says_how_far_through_the_session(app):
    segs = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18."), seg(100, DM, "Make an athletics check."),
            seg(104, "s2", "Twelve."), seg(200, DM, "Okay, that's it for tonight.")]
    ov = {}
    d = _dialog(segs, ov)
    second = [x for x in d.all_rows if x.get("role") == "check"][-1]
    ov[(second["key"], "checked")] = ov[(second["main_key"], "checked")] = "1"   # v2.121: a folder is done with the roll in it
    d._rebuild()
    text = d.progress.text()
    assert "1 of 2 checked" in text and "of 00:03:22" in text and "1 unticked before that" in text
    d.close()


# ---- re-transcribing a stretch with an old line in it -------------------------------------------------------------------

CURRENT = [seg(100, DM, "Now we're back to the top of the order and the goblin swings at you and misses", end=132, i="old"),
           seg(101, DM, "Now we're back to the top of the order", end=105, reviewed=True, i="r1"),
           seg(106, DM, "and the goblin swings at you", end=110, reviewed=True, i="r2"),
           seg(120, "s1", "Nice, it misses.", end=122, i="u1")]
NEW = [seg(101, "", "Now we are back at the top of the order", end=105, i="n1"),
       seg(120, "", "Nice, it missed.", end=122, i="n2")]


def test_an_old_line_does_not_lock_the_stretch_together():
    assert leftover_ids(CURRENT) == {"old"}
    slots = build_slots(CURRENT, NEW, 100.0, 132.0)
    old = [s for s in slots if can_remove(s)]
    assert len(old) == 1 and old[0]["current"][0]["_edit_id"] == "old"
    assert any(s["current"] and s["current"][0]["_edit_id"] == "u1" and not s["locked"] for s in slots)   # not swallowed


def test_remove_old_line_and_replace_reviewed_in_one_row_only():
    slots = build_slots(CURRENT, NEW, 100.0, 132.0)
    choices = [REMOVE if can_remove(s) else NEW_ALL if (s["locked"] and s["new"]) else "keep" for s in slots]
    merged, summary = apply_choices(CURRENT, slots, choices, new_id=iter(["x1", "x2"]).__next__)
    ids = [s["_edit_id"] for s in merged]
    assert "old" not in ids and "u1" in ids and "r2" in ids
    assert "r1" not in ids and summary["reviewed_removed"] == 1   # only the row you chose


def test_a_roll_you_added_with_no_number_keeps_its_who(app):
    a = {"check": "Roll (check not said)", "who": "Tov", "lines": {"roll": "e24"}, "start": 24.0, "end": 26.0,
         "edit_id": "e24", "text": "I got 73."}
    d = _dialog(LOOT, {("added|1", "added"): json.dumps(a)})
    row = next(x for x in d.all_rows if x["type"] == "roll" and x["event"].get("added_key"))
    assert row["character"] == "Tov"
    d.close()


def test_the_note_written_from_the_details():
    n = compose_note({"check": "DM attack", "who": "Mira", "target": "Grik the Goblin", "total": 23, "ac": 15, "outcome": "pass",
                      "damage": 9, "effect": "down"})
    assert n == "Grik the Goblin attacks Mira: 23 vs AC 15, hits, 9 damage taken; Mira goes down"
    assert compose_note({"check": "Loot", "who": "Tov", "total": 6, "found": "a ring"}) == "Tov rolls for loot: 6 on 1d100; found a ring"
    assert damage_said("You take nine damage.") == 9 and damage_said("Okay.") is None


def test_loot_can_be_any_dice():
    a = dict(_loot_json(), die=6, dice=2, total=9)
    r = event_from_manual(a, "added|1", LOOT)["results"][0]
    assert r["kind"] == "other" and r["die_size"] == 6 and r["dice_count"] == 2
    from app.roll_finder_dialog import read_as
    assert read_as(r) == "2d6 9"
