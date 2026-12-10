"""v2.79: Said as joking, details pane editing, creature saves as the DM's, bare numbers in a turn, fights without
initiative, combat words. Made-up names and lines only."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from app.roll_finder import fight_starts, find_rolls, npc_roller
from app.talk_kind import KINDS, minutes_by_kind, next_kind


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_joking_is_a_said_as_choice_and_counted_apart():
    assert "chat" in [k for k, _i, _l in KINDS]
    assert next_kind("npc") == "narration" and next_kind("table") == "chat" and next_kind("chat") == ""
    segs = [{"start": 0.0, "end": 60.0, "text": "Ha, my cat just knocked the dice off the table again."}]
    assert minutes_by_kind(segs, {"0.00": "chat"})["chat"] == 60.0


def test_the_talk_line_names_joking_only_when_set():
    from app.session_note import talk_split_line
    segs = [{"start": 0.0, "end": 120.0, "text": "I draw my sword and step forward slowly.", "speaker_id": "s1"},
            {"start": 130.0, "end": 190.0, "text": "Anyone want pizza after this?", "speaker_id": "s1"}]
    assert "joking" not in talk_split_line(segs, {}, {})
    assert "1 min joking / off topic" in talk_split_line(segs, {"130.00": "chat"}, {})


def test_a_creature_named_by_the_dm_is_the_one_rolling():
    assert npc_roller("The goblin makes a Dexterity saving throw.") == "goblin"
    assert npc_roller("It fails its Wisdom save.") == "it"
    assert npc_roller("You make a Dexterity save.") == ""
    assert npc_roller("He makes a Strength check.") == ""   # he / she may be a character


def _segs(lines, step=6.0):
    return [{"_edit_id": f"l{i}", "start": 10.0 + i * step, "end": 12.0 + i * step, "speaker_id": s, "text": t}
            for i, (s, t) in enumerate(lines)]


def test_a_bare_number_in_your_turn_is_an_attack_and_closes_the_creatures_save():
    ev = find_rolls(_segs([("s0", "The goblin makes a Dexterity saving throw."), ("s0", "It rolled a 12."),
                           ("s0", "Robin, you're up."), ("s1", "Seventeen.")]), dm={"s0"})
    assert ev[0]["check"] == ("save", "DEX") and ev[0].get("npc") == "goblin"
    assert [r["total"] for r in ev[0]["results"]] == [12]
    assert ev[1]["check"] == ("attack", None) and ev[1].get("turn_guess") and ev[1]["results"][0]["total"] == 17


def test_a_bare_number_without_a_turn_given_is_left_alone():
    ev = find_rolls(_segs([("s0", "Okay, the door creaks open."), ("s1", "Seventeen.")]), dm={"s0"})
    assert not any(e.get("turn_guess") for e in ev)


def test_combat_words_make_the_next_number_an_attack():
    ev = find_rolls(_segs([("s2", "I use my bonus action to go for it."), ("s2", "That's a 14.")]), dm={"s0"})
    assert ev and ev[0]["check"][0] == "attack"


def test_a_fight_without_initiative_starts_at_its_first_attack():
    events = [{"start": 100.0, "check": ("skill", "Perception")}, {"start": 900.0, "check": ("attack", None)},
              {"start": 930.0, "check": ("damage", None)}, {"start": 2000.0, "check": ("initiative", None)},
              {"start": 2030.0, "check": ("attack", None)}]
    assert fight_starts(events) == [900.0, 2000.0]
    segs = [{"start": 3000.0, "text": "I dash behind the cart."}]
    assert fight_starts(events, segs) == [900.0, 2000.0, 3000.0]


def test_the_details_pane_sets_pass_fail_like_the_list(app):
    from test_v261_folders import ATTACK, _dialog
    from PySide6.QtWidgets import QComboBox
    overrides = {}
    d = _dialog(ATTACK, overrides)
    i = next(n for n, x in enumerate(d.shown) if x["type"] == "roll" and x["kind"] == "roll")
    d.table.setRowHidden(i, False)
    d._show_details(i)
    boxes = d._detail_edit.findChildren(QComboBox)
    assert boxes, "no boxes in the details pane"
    out = next(b for b in boxes if b.findData("fail") >= 0)
    out.setCurrentIndex(out.findData("fail"))
    assert any(f == "outcome" and v == "fail" for (_k, f), v in overrides.items())
    d.close()


def test_said_as_click_sets_every_selected_line(app, tmp_path):
    import json
    from PySide6.QtCore import QItemSelectionModel
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": float(i * 3), "end": float(i * 3 + 2), "speaker_id": "S1", "text": t}
            for i, t in enumerate(["Ha, my cat is on the map again.", "Who brought the snacks tonight?", "I draw my sword."])]
    run = {"id": "run-79", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": "{}", "text_content": "", "metadata_json": "{}", "language": "en", "model_name": "large-v3",
           "created_at": "2026-12-09", "device": "cpu", "compute_type": "int8"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1300, 800); ed.show(); app.processEvents()
    try:
        sm = ed.table.selectionModel()
        for r in (0, 1):
            sm.select(ed.table.model().index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)
        ed._cw(0, 6).click()   # first click: 🎭 on both selected lines
        assert ed._cw(0, 6).text() == "🎭" and ed._cw(1, 6).text() == "🎭"
        for _ in range(4):
            ed._cw(0, 6).click()   # 🗨, 📜, 🎲, 😂
        assert ed._cw(0, 6).text() == "😂" and ed._cw(1, 6).text() == "😂"
        assert "Set by you" in ed._cw(1, 6).toolTip() and "Set by you" not in ed._cw(2, 6).toolTip()
    finally:
        ed.close()
