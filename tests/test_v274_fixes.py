"""v2.74: Add roll keeps lines far from the roll, Possible rolls drops a line once its roll is added, healing worked out
from damage taken, notes that stay until clicked, a voice group not renamed by a few seconds of Reviewed lines, Tab to
the next line, remembered initials, the log cut by size, stat blocks read out, damage that "would have" happened and
the score check. Made-up names and lines only."""
import json
import os

import pytest

from tests.test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---- Add roll: a chosen line more than three minutes from the roll ---------------------------------------------------

def test_lines_chosen_far_from_the_roll_stay_in_the_window():
    from app.manual_roll import chosen_line_ids, lines_for_window, lines_near
    segs = [seg(10, DM, "Make a death save."), seg(300, "s1", "Was it a 1? Yes."), seg(310, "s2", "I heal her.")]
    a = {"lines": {"ask": "e10", "roll": "e300", "result": "e310", "damage": ["e310"]}, "against": [{"line": "e10"}]}
    assert chosen_line_ids(a) == ["e10", "e300", "e310"]
    assert [s["_edit_id"] for s in lines_near(segs, 300.0)] == ["e300", "e310"]             # the ask is 290 s before
    assert [s["_edit_id"] for s in lines_for_window(segs, 300.0, chosen_line_ids(a))] == ["e10", "e300", "e310"]


def test_editing_an_added_roll_keeps_its_far_ask_line(app):
    from app.roll_finder_dialog import AddRollDialog
    from app.manual_roll import chosen_line_ids, lines_for_window
    segs = [seg(10, DM, "Make a death save."), seg(300, "s1", "Was it a 1? Yes."), seg(310, "s2", "I heal her.")]
    a = {"check": "Death save", "nat": 1, "who": "Mira", "lines": {"ask": "e10", "roll": "e300", "result": "e310"},
         "start": 300.0, "end": 302.0, "edit_id": "e300"}
    dlg = AddRollDialog(["Mira", "Tov"], "x", "00:05:00", None, lines=lines_for_window(segs, 300.0, chosen_line_ids(a)),
                        anchor_id="e300", existing=a)
    assert dlg.values()["lines"]["ask"] == "e10"
    dlg.close()


# ---- Possible rolls ---------------------------------------------------------------------------------------------------

def test_a_line_you_added_a_roll_on_is_no_longer_a_possible_roll(app):
    segs = [seg(10, DM, "Okay Robin, your turn."), seg(14, "s1", "Hmm, fourteen I think."), seg(40, "s2", "Lovely weather.")]   # v2.79: a bare number is now a found roll
    a = {"check": "Acrobatics check", "total": 6, "who": "Mira", "lines": {"ask": "e10", "roll": "e14"}, "checked": True,
         "start": 14.0, "end": 16.0, "edit_id": "e14", "text": "Hmm, fourteen I think."}
    d = _dialog(segs, {})
    before = [c["edit_id"] for c in d._possible_list()]
    d.close()
    d = _dialog(segs, {("added|1", "added"): json.dumps(a)})
    after = [c["edit_id"] for c in d._possible_list()]
    d.close()
    assert "e14" in before and "e14" not in after


def test_a_number_with_advantage_is_not_called_damage():
    from app.possible_rolls import probably
    ask = "So, you take five points of fire damage, I need you to give me an acrobatics check to see."
    assert probably("ask", ask, "Six with advantage.") == "Acrobatics check"
    assert probably("ask", "Roll damage.", "Nine with disadvantage.") == ""
    assert probably("ask", "Roll damage.", "Nine.") == "Damage"


# ---- healing worked out from damage taken ----------------------------------------------------------------------------

def test_healing_is_worked_out_from_damage_taken_when_the_die_can_give_it():
    from app.unsaid_healing import tracked_amount, note_for
    c = {"start": 900.0, "item": "pastie", "dice": "1d6", "estimate": 4, "low": 1, "high": 5, "die_low": 1, "die_high": 6,
         "missing": 5, "missing_at": 910.0}
    rows = [{"kind": "taken", "target": "Tov", "amount": 6, "start": 100.0}, {"kind": "taken", "target": "Tov", "amount": 4, "start": 200.0},
            {"kind": "healing", "vs": "Tov", "total": 2, "start": 300.0}, {"kind": "taken", "target": "Tov", "amount": 9, "start": 950.0},
            {"kind": "taken", "target": "Mira", "amount": 30, "start": 100.0}]
    amount, how = tracked_amount(c, rows, "Tov")          # 10 taken, 2 healed = 8 missing before; 5 after: healed 3
    assert amount == 3 and "10 damage taken" in how and "worked out" in how
    assert "worked out" in note_for(dict(c, how=how))
    amount, how = tracked_amount(c, rows, "Mira")         # 30 - 5 = 25: a d6 cannot give that
    assert amount is None and "cannot give" in how
    assert tracked_amount(c, [], "Tov") == (None, "no damage to them is recorded before this, so the die's average is used")
    assert tracked_amount(dict(c, missing=None), rows, "Tov") == (None, "")


# ---- notes stay until clicked ----------------------------------------------------------------------------------------

def test_a_note_stays_until_clicked_unless_turned_off(app, monkeypatch):
    from PySide6.QtWidgets import QDialog, QVBoxLayout
    from app import notices
    w = QDialog(); QVBoxLayout(w); w.show()
    bar = notices.attach(w)
    monkeypatch.setattr(notices, "stay", lambda: True)
    notices.notify("Hello there.", w)
    assert bar.isVisible() and not bar._timer.isActive()
    monkeypatch.setattr(notices, "stay", lambda: False)
    notices.notify("Hello again.", w)
    assert bar._timer.isActive() and bar._timer.interval() == notices.SHOW_MS
    bar._timer.stop(); w.close()


# ---- speaker identification ------------------------------------------------------------------------------------------

def _vec(i):
    v = [0.0] * 6; v[i] = 1.0
    return v


def test_a_few_seconds_of_reviewed_lines_do_not_rename_another_persons_voice_group():
    """The Session 4 fault: three Reviewed lines of about a second each, said over another player, turned that
    player's whole voice group into the DM."""
    from app.speaker_recheck import recheck_segments, summarise_report
    smap = {"SPEAKER_03": {"role": "Player", "player": "Robin"}, "SPEAKER_04": {"role": "DM", "player": "Pat"}}
    turns = [{"start": 0.0, "end": 600.0, "speaker_id": "C3"}, {"start": 600.0, "end": 1500.0, "speaker_id": "C0"}]
    segs = [{"start": 10.0, "end": 11.0, "speaker_id": "SPEAKER_04", "speaker_confirmed": True, "text": "a", "_edit_id": "a"},
            {"start": 12.0, "end": 13.2, "speaker_id": "SPEAKER_04", "speaker_confirmed": True, "text": "b", "_edit_id": "b"},
            {"start": 14.0, "end": 15.1, "speaker_id": "SPEAKER_04", "speaker_confirmed": True, "text": "c", "_edit_id": "c"},
            {"start": 100.0, "end": 104.0, "speaker_id": "", "text": "d", "_edit_id": "d"},
            {"start": 700.0, "end": 704.0, "speaker_id": "", "text": "e", "_edit_id": "e"}]
    prints = [{"name": "Robin", "role": "Player", "vector": _vec(3)}, {"name": "Pat", "role": "DM", "vector": _vec(0)}]
    cen = {"C3": _vec(3), "C0": _vec(0)}
    new, _updates, rep = recheck_segments(segs, turns, smap, cen, prints)
    by = {s["_edit_id"]: s["speaker_id"] for s in new}
    assert by["d"] == "SPEAKER_03" and by["e"] == "SPEAKER_04"          # the group is Robin's, by voice
    assert [by[k] for k in "abc"] == ["SPEAKER_04"] * 3                 # the Reviewed lines are untouched
    assert rep["doubted"] and rep["doubted"][0]["voice"] == "robin"
    assert "matched by voice instead" in summarise_report(rep, smap)
    # with no voiceprint to contradict them, the Reviewed lines still decide (as before)
    new, _u, rep = recheck_segments(segs, turns, smap, cen, [])
    assert {s["_edit_id"]: s["speaker_id"] for s in new}["d"] == "SPEAKER_04" and not rep["doubted"]


def test_a_player_mapped_twice_uses_the_entry_that_has_lines():
    from app.speaker_recheck import recheck_segments, summarise_report
    smap = {"SPEAKER_01": {"role": "Player", "player": "Jo"}, "SPEAKER_02": {"role": "Player", "player": "Jo"}}
    turns = [{"start": 0.0, "end": 300.0, "speaker_id": "C4"}]
    segs = [{"start": 5.0, "end": 9.0, "speaker_id": "SPEAKER_02", "text": "a", "_edit_id": "a"},
            {"start": 20.0, "end": 24.0, "speaker_id": "SPEAKER_02", "text": "b", "_edit_id": "b"}]
    new, _u, rep = recheck_segments(segs, turns, smap, {"C4": _vec(4)}, [{"name": "Jo", "role": "Player", "vector": _vec(4)}])
    assert {s["speaker_id"] for s in new} == {"SPEAKER_02"}
    assert "SPEAKER_01 has no lines" in summarise_report(rep, smap)


# ---- editor: Tab and initials ----------------------------------------------------------------------------------------

def test_own_initials_and_remembered_choices_settle_an_initial():
    from app.markup_split import initials_lookup, own_initials, resolve_with_codes
    people = [{"sid": "s1", "player": "Alex", "nicknames": [], "character": "Bram", "role": "Player", "lines": 5},
              {"sid": "s2", "player": "Jo", "nicknames": [], "character": "Ash Jarrow", "role": "Player", "lines": 5},
              {"sid": "s3", "player": "Jess", "nicknames": [], "character": "Mira", "role": "Player", "lines": 5}]
    codes, own = initials_lookup(people), own_initials(people)
    sids, unknown, amb = resolve_with_codes([("A", "x"), ("J", "y")], {}, codes, {}, own)
    assert sids[0] == "s1" and amb == {"j": ["s2", "s3"]} and not unknown      # {A} = the player Alex, not Jo's Ash
    sids, _u, amb = resolve_with_codes([("A", "x"), ("J", "y")], {}, codes, {"j": "s3"}, own)
    assert sids == ["s1", "s3"] and amb == {}                                  # {J} as you chose before
    _s, _u, amb = resolve_with_codes([("A", "x")], {}, codes)                   # the old call still asks
    assert amb == {"a": ["s1", "s2"]}


def _editor(tmp_path, n=6):
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": float(i * 3), "end": float(i * 3 + 2), "speaker_id": "SPEAKER_00", "text": f"Line {i} of the night.",
             "speaker_confirmed": False} for i in range(n)]
    run = {"id": "run-1", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": json.dumps({"SPEAKER_00": {"role": "Player", "player": "Robin"}}), "text_content": "",
           "metadata_json": "{}", "language": "en", "model_name": "large-v3", "created_at": "2026-12-09", "device": "cpu",
           "compute_type": "int8"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1300, 800); ed.show()
    return ed


def test_tab_in_a_lines_text_goes_to_the_next_lines_text(app, tmp_path):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    ed = _editor(tmp_path)
    ed._ensure_row(0)
    first = ed.table.cellWidget(0, 3)
    first.setFocus()
    QApplication.sendEvent(first, QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier, "\t"))
    assert ed.table.currentRow() == 1 and "\t" not in ed._row_text(0)
    second = ed.table.cellWidget(1, 3)
    QApplication.sendEvent(second, QKeyEvent(QEvent.KeyPress, Qt.Key_Backtab, Qt.ShiftModifier))
    assert ed.table.currentRow() == 0
    ed.close()


def test_the_initials_you_choose_are_remembered(app, tmp_path):
    ed = _editor(tmp_path)
    assert ed._initial_defaults() == {}
    ed._save_initial_defaults({"j": "Jess"})
    assert ed._initial_defaults() == {"j": "Jess"}
    ed.forget_initials()
    assert ed._initial_defaults() == {}
    ed.close()


# ---- housekeeping and the roll finder's rules ------------------------------------------------------------------------

def test_a_big_log_is_put_aside_not_deleted(tmp_path):
    from app.cleanup import cut_log, old_logs
    log = tmp_path / "LocalSessionKeeper.log"
    log.write_bytes(b"x" * 50)
    assert cut_log(log, limit=100) is None and log.exists()
    new = cut_log(log, limit=10, stamp="20261209_010203")
    assert new.name == "LocalSessionKeeper_20261209_010203.log" and new.read_bytes() == b"x" * 50 and not log.exists()
    log.write_bytes(b"new")
    assert [p.name for p, _s, _t in old_logs(tmp_path)] == ["LocalSessionKeeper_20261209_010203.log"]


def test_a_stat_block_read_out_is_not_a_roll():
    from app.roll_finder import read_results
    assert read_results("It does an average of 6 damage a hit, two attacks, and +5 to hit.") == []
    assert read_results("That's a 17 to hit.")


def test_damage_that_would_have_happened_is_not_damage_taken():
    from app.roll_finder import find_damage_taken
    line = lambda t: [{"start": 1.0, "end": 2.0, "text": t, "_edit_id": "a", "speaker_id": "s0"}]
    assert find_damage_taken(line("If he had not got out he would have taken 20 damage in there.")) == []
    assert len(find_damage_taken(line("You take 8 points of fire damage."))) == 1
    assert len(find_damage_taken(line("He would have died. You take 5 damage."))) == 1


def test_the_score_check_fails_only_when_fewer_rolls_are_found():
    from app.roll_eval import worse_than
    assert worse_than({"TOTAL": {"found": 72}}, {"TOTAL": {"found": 71}})
    assert not worse_than({"TOTAL": {"found": 72}}, {"TOTAL": {"found": 72}})
    assert not worse_than({"TOTAL": {"found": 72}}, {"TOTAL": {"found": 75}})


def test_run_tests_bat_keeps_windows_line_endings_and_scores_the_roll_finder():
    raw = open(os.path.join(os.path.dirname(__file__), "..", "RUN_TESTS.bat"), "rb").read()
    assert raw.count(b"\r\n") == raw.count(b"\n") and raw.count(b"\r") == raw.count(b"\r\n")
    assert b"app.roll_eval --check baseline" in raw and b'"data\\roll_answers\\scores\\baseline.json"' in raw
