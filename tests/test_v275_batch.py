"""v2.75: death saves per fall, speaking time, "to remember" lines and the session note parts that use them, bookmarks,
Reviewed for a run of lines by one speaker, lines repeated word for word, the Unknown speakers order and the roll
finder's open asks. Made-up names and lines only."""
import json

import pytest


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def save(t, who, outcome="", nat=None, **more):
    return dict({"kind": "roll", "check_kind": "death", "start": float(t), "character": who, "outcome": outcome, "nat": nat,
                 "total": nat}, **more)


# ---- death saves per fall ---------------------------------------------------------------------------------------------

def test_a_fall_counts_its_saves_and_ends_when_healed_with_the_healer_named():
    from app.death_saves import death_saves, line, tally
    rows = [{"kind": "taken", "start": 100.0, "target": "Mira", "amount": 14, "effect": "down", "vs": "Ogre"},
            save(120, "Mira", "pass"), save(150, "Mira", "fail"),
            {"kind": "healing", "start": 170.0, "character": "Tov", "vs": "Mira", "total": 7},
            save(400, "Mira", "pass")]   # a later save with no fall marked: its own fall
    falls = death_saves(rows)
    assert len(falls) == 2
    first = falls[0]
    assert (first["who"], first["marked"], first["cause"]) == ("Mira", True, "Ogre")
    assert (first["successes"], first["failures"], first["ended"], first["by"], first["ended_at"]) == (1, 1, "healed", "Tov", 170.0)
    assert tally(first) == "1 passed, 1 failed"
    assert line(first, lambda t: f"{t:.0f}") == "Mira: 2 death saves (1 passed, 1 failed), healed by Tov at 170"
    assert (falls[1]["marked"], falls[1]["ended"], len(falls[1]["saves"])) == (False, "", 1)
    assert line(falls[1]).endswith("ending not in the rows")


def test_natural_one_is_two_failures_and_three_failures_is_died():
    from app.death_saves import death_saves
    f = death_saves([save(10, "Tov", "fail", nat=1), save(20, "Tov", "fail")])[0]
    assert [s["what"] for s in f["saves"]] == ["two failures", "failure"]
    assert (f["failures"], f["ended"], f["ended_at"]) == (3, "died", 20.0)


def test_natural_twenty_is_back_up_and_three_successes_is_stable():
    from app.death_saves import death_saves, ending
    up = death_saves([save(10, "Tov", "pass", nat=20)])[0]
    assert (up["ended"], up["saves"][0]["what"], up["successes"]) == ("nat20", "back up", 0)
    stable = death_saves([save(10, "Mira", "pass"), save(20, "Mira", "pass"), save(30, "Mira", "pass")])[0]
    assert stable["ended"] == "stable" and ending(stable, lambda t: f"{t:.0f}") == "stable after three successes at 30"


def test_rows_not_counted_and_other_people_are_left_out():
    from app.death_saves import death_saves
    rows = [save(10, "Mira", "fail"), dict(save(12, "Mira", "fail"), kind="ignored"), dict(save(13, "Mira", "fail"), kind="roll_repeat"),
            save(14, "Mira"),                                                      # Pass / fail not set
            {"kind": "healing", "start": 15.0, "character": "Tov", "vs": "Sorrel", "total": 5},   # healing someone else
            {"kind": "roll", "check_kind": "skill", "start": 16.0, "character": "Mira", "outcome": "fail"},
            {"kind": "taken", "start": 30.0, "target": "Mira", "effect": "died"}]
    falls = death_saves(rows)
    assert len(falls) == 1
    assert (falls[0]["failures"], falls[0]["unknown"], falls[0]["ended"], len(falls[0]["saves"])) == (1, 1, "died", 2)


def test_falls_are_kept_apart_by_session():
    from app.death_saves import death_saves
    falls = death_saves([dict(save(10, "Mira", "fail"), session="A"), dict(save(10, "Mira", "pass"), session="B")])
    assert [(f["session"], f["failures"], f["successes"]) for f in falls] == [("A", 1, 0), ("B", 0, 1)]


# ---- speaking time ----------------------------------------------------------------------------------------------------

SMAP = {"s0": {"role": "DM", "player": "Quill"}, "s1": {"role": "Player", "player": "Robin", "character": "Mira"},
        "s2": {"role": "Player", "player": "Robin"}, "s3": {"role": "Unknown"}}


def line_(t, end, sid, text="Some words said here."):
    return {"start": float(t), "end": float(end), "speaker_id": sid, "text": text}


def test_speaking_time_adds_two_speaker_ids_of_one_player():
    from app.talk_time import by_person, by_speaker, minutes_text, share_text
    segs = [line_(0, 600, "s0"), line_(600, 720, "s1"), line_(720, 900, "s2"), line_(900, 930, "s3"), line_(930, 931, "")]
    assert by_speaker(segs)["s0"] == (600.0, 1)
    people = by_person(segs, SMAP)
    assert [(p[0], p[2], p[3]) for p in people] == [("Quill", 600.0, 1), ("Robin", 300.0, 2), ("s3", 30.0, 1), ("", 1.0, 1)]
    assert people[1][1] == "Player"
    assert (minutes_text(600), minutes_text(4320), minutes_text(20)) == ("10 min", "1 h 12 min", "under a minute")
    assert share_text(300, 900) == "33%" and share_text(1, 0) == ""


def test_to_remember_lists_only_lines_that_say_so():
    from app.talk_time import to_remember
    segs = [line_(5, 7, "s0", "Do you remember the tower?"),                     # a question, not a reminder
            line_(10, 12, "s1", "Don't forget we owe the smith forty gold."),
            line_(20, 22, "s0", "Next session we start at the bridge."),
            line_(30, 31, "s1", "Remind me."),                                   # too short to mean anything
            line_(40, 42, "s2", "We still need to find the missing key.")]
    found = to_remember(segs, lambda sid: SMAP.get(sid, {}).get("player", "?"))
    assert [(n["start"], n["who"]) for n in found] == [(10.0, "Robin"), (20.0, "Quill"), (40.0, "Robin")]
    assert len(to_remember(segs, limit=1)) == 1


# ---- the session note -------------------------------------------------------------------------------------------------

def test_session_note_has_speaking_time_to_remember_and_death_saves():
    from app.session_note import SECTIONS, build_sections, merge_note, new_note
    segs = [line_(0, 600, "s0", "Next session we start at the bridge."), line_(600, 900, "s1", "I open the door.")]
    rows = [save(700, "Mira", "pass", checked=True), {"kind": "healing", "start": 720.0, "character": "Tov", "vs": "Mira", "total": 6}]
    parts = build_sections("Game 1", SMAP, roll_rows=rows, segments=segs)
    assert "- DM: Quill · 10 min talking, 67%" in parts["party"]
    assert "(Robin) · 5 min talking, 33%" in parts["party"] and "- Recording: 15 min" in parts["party"]
    assert "0:00:00 **Quill**: Next session we start at the bridge." in parts["remember"]
    assert "Mira: 1 death save (1 passed, 0 failed), healed by Tov at 0:12:00" in parts["combat"]
    assert ("remember", "To remember") in SECTIONS
    # a note exported before v2.75 gets the new part before "My notes"; without the lines, nothing new is claimed
    old = build_sections("Game 1", SMAP)
    assert old["remember"] == "_Nothing said to remember was found._" and "talking" not in old["party"]
    note = new_note("Game 1", "Camp", "", {k: v for k, v in old.items() if k != "remember"}).replace(
        "## To remember\n\n%% sk:begin remember %%\n\n%% sk:end remember %%\n\n", "")
    assert "To remember" not in note
    text, _replaced, added = merge_note(note, parts)
    assert added == ["remember"] and text.index("## To remember") < text.index("## My notes")


# ---- bookmarks and repeated lines ---------------------------------------------------------------------------------------

def test_bookmarks_toggle_by_start_time_and_stay_in_time_order():
    from app.talk_time import is_marked, toggle
    marks, added = toggle([], 30.0, "  The door   opens. ")
    assert added and marks == [{"t": 30.0, "text": "The door opens."}]
    marks, _ = toggle(marks, 12.5, "First")
    assert [m["t"] for m in marks] == [12.5, 30.0] and is_marked(marks, 30.02) and not is_marked(marks, 31.0)
    marks, added = toggle(marks, 30.0)
    assert not added and [m["t"] for m in marks] == [12.5]


def test_repeated_lines_lists_the_repeats_only():
    from app.talk_time import repeated_lines
    segs = [line_(0, 2, "s1", "I will go to the door."), line_(3, 5, "s1", "I will go to the door!"),
            line_(6, 8, "s1", "i will go to the door"), line_(9, 10, "s1", "Yeah. Yeah."), line_(11, 12, "s2", "Yeah. Yeah."),
            line_(100, 102, "s1", "I will go to the door.")]   # long after: said again for real
    assert repeated_lines(segs) == {1, 2}


def _editor(tmp_path, speakers):
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": float(i * 3), "end": float(i * 3 + 2), "speaker_id": sid, "text": f"Line {i} of the night is here.",
             "speaker_confirmed": False} for i, sid in enumerate(speakers)]
    run = {"id": "run-75", "recording_id": "rec-1", "recording_name": "Game 1.m4a", "segments_json": json.dumps(segs),
           "speaker_map_json": json.dumps({"SPEAKER_00": {"role": "Player", "player": "Robin"},
                                           "SPEAKER_01": {"role": "DM", "player": "Quill"}}), "text_content": "",
           "metadata_json": "{}", "language": "en", "model_name": "large-v3", "created_at": "2026-12-09", "device": "cpu",
           "compute_type": "int8"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1300, 800); ed.show()
    return ed


def test_ctrl_b_bookmarks_a_line_and_the_filter_shows_only_those(app, tmp_path):
    ed = _editor(tmp_path, ["SPEAKER_00"] * 5)
    ed.table.setCurrentCell(2, 3)
    ed.toggle_bookmark()
    assert [m["t"] for m in ed.bookmarks()] == [6.0]
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("marks"))
    ed.apply_speaker_filter()
    assert [r for r in range(5) if not ed.table.isRowHidden(r)] == [2]
    ed.toggle_bookmark()   # again on the same line: the bookmark is taken off
    assert ed.bookmarks() == [] and all(ed.table.isRowHidden(r) for r in range(5))
    ed.close()


def test_review_run_ticks_to_the_next_speaker_change_and_one_undo_takes_it_back(app, tmp_path):
    ed = _editor(tmp_path, ["SPEAKER_01", "SPEAKER_00", "SPEAKER_00", "SPEAKER_00", "SPEAKER_01", "SPEAKER_00"])
    ed.table.setCurrentCell(1, 3)
    assert ed._run_rows(1) == [1, 2, 3]
    ed.review_run()
    assert [ed._row_reviewed(r) for r in range(6)] == [False, True, True, True, False, False]
    ed.undo()
    assert not any(ed._row_reviewed(r) for r in range(6))
    ed.close()


def test_loop_filter_also_shows_a_line_said_again_word_for_word(app, tmp_path):
    ed = _editor(tmp_path, ["SPEAKER_00"] * 4)
    ed._set_row_text(2, ed._row_text(1))
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("loops"))
    ed.apply_speaker_filter()
    assert [r for r in range(4) if not ed.table.isRowHidden(r)] == [2]
    ed.close()


# ---- windows --------------------------------------------------------------------------------------------------------------

def test_unknown_speakers_lists_the_longest_talker_first_with_the_time(app):
    from PySide6.QtCore import Qt
    from app.review_windows import UnknownSpeakersDialog
    segs = [dict(line_(0, 10, "S4"), _edit_id="a"), dict(line_(10, 200, "S7"), _edit_id="b"), dict(line_(200, 205, "S4"), _edit_id="c")]
    d = UnknownSpeakersDialog(segs, ["S1", "S4", "S7"], ["S4", "S7"], lambda s: s, lambda t: f"{t:.0f}")
    assert [d.who.item(i).data(Qt.UserRole) for i in range(d.who.count())] == ["S7", "S4"]
    assert d.who.item(0).text() == "S7 · 1 line(s) · 3 min" and d.who.item(1).text() == "S4 · 2 line(s) · under a minute"
    d.close()


def test_open_ask_is_a_roll_asked_for_with_no_number_not_yet_settled():
    from app.roll_finder_dialog import open_ask
    assert open_ask({"type": "roll", "result": None, "outcome": ""})
    assert not open_ask({"type": "roll", "result": {"total": 12}, "outcome": ""})
    assert not open_ask({"type": "roll", "result": None, "outcome": "none"})      # set to No roll
    assert not open_ask({"type": "roll", "result": None, "outcome": "ignore"})
    assert not open_ask({"type": "line", "result": None, "outcome": ""})
    assert not open_ask({"type": "roll", "result": None, "outcome": "", "dm_attack": True})


def test_going_down_again_before_any_save_is_the_same_fall():
    from app.death_saves import death_saves
    down = lambda t: {"kind": "taken", "start": float(t), "target": "Mira", "amount": 5, "effect": "down", "vs": "Ogre"}
    falls = death_saves([down(10), down(40), save(50, "Mira", "fail"), down(90), save(95, "Mira", "pass")])
    assert [(f["start"], len(f["saves"])) for f in falls] == [(10.0, 1), (90.0, 1)]


# ---- v2.75.1 ---------------------------------------------------------------------------------------------------------

def test_score_per_kind_lists_the_weakest_kind_first():
    from app.roll_eval import kind_lines
    lines = kind_lines({"attack": {"found": 9, "missed": 1}, "save": {"found": 1, "missed": 1}, "loot": {"found": 0, "missed": 0}})
    assert lines[0].startswith("By kind") and lines[1].split() == ["save", "1/2", "50%"] and lines[2].split() == ["attack", "9/10", "90%"]
    assert kind_lines({}) == []


def test_possible_roll_why_names_the_time_of_an_ask_on_another_line():
    from app.roll_finder_dialog import why_with_ask
    c = {"why": "after an ask", "start": 100.0, "trigger_text": "Give me a check.", "trigger_start": 92.0}
    assert why_with_ask(c, lambda t: f"00:01:{int(t) - 60:02d}.000") == "after an ask (asked at 00:01:32)"
    assert why_with_ask(dict(c, trigger_start=100.2), str) == "after an ask"       # the ask is the same line
    assert why_with_ask({"why": "a number alone", "start": 5.0}, str) == "a number alone"
