"""v2.110: faults of v2.105 to v2.109 found by a review. Each fails on v2.109. Made-up lines and names."""
import json

import pytest
from PySide6.QtCore import Qt

from app.roll_finder import check_label, find_rolls, roll_key
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)
from tests.test_v2106_right_next import e, show   # noqa: F401 (fixture)
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)

ATTACK = [(0, "s1", "12 plus 5."), (2, DM, "That'll hit."), (4, "s1", "Okay, that's a d6."), (8, "s1", "Five plus three.")]


@pytest.mark.parametrize("tail", [[], [(11, "s1", "Eight damage.")], [(10, DM, "Eight damage?")]])
def test_damage_said_again_is_counted_once_not_never(app, tail):   # noqa: F811
    d = _dialog([seg(*x) for x in ATTACK + tail])
    assert [x["damage"] for x in d.log_rows() if x["kind"] == "damage"] == [8]; d.close()


def test_your_choice_on_the_first_row_covers_the_whole_roll(app):   # noqa: F811
    segs = [seg(0, "s1", "12 plus 5."), seg(2, DM, "That'll hit."), seg(6, "s2", "I got 9.")]; rolls = lambda d: [r for r in d.all_rows if r["type"] == "roll"]
    d = _dialog(segs); key = rolls(d)[0]["key"]; assert [r["check"][0] for r in rolls(d)] == ["attack", "unknown"]; d.close()
    d = _dialog(segs, {(key, "check"): check_label(("skill", "Stealth"))}); assert [r["check"] for r in rolls(d)] == [("skill", "Stealth")] * 2; d.close()


def test_choices_saved_while_the_kind_was_unknown_still_find_their_row():
    (ev,) = find_rolls([dict(seg(*x), _edit_id=str(n)) for n, x in enumerate(ATTACK)], dm={DM})
    assert ev["check"][0] == "attack" and roll_key(ev, 0) == "0.0|unknown||0"


def test_the_buttons_leave_you_in_the_line_you_type_in(e):   # noqa: F811
    assert e.right_next_btn.focusPolicy() == Qt.NoFocus and all(b.focusPolicy() == Qt.NoFocus for b in e.voice_guess_btns)


def test_alt_enter_is_the_button_in_the_list_of_words_as_heard(e):   # noqa: F811
    show(e, "heard"); e.table.setCurrentCell(3, 3); e.review_and_check_next()
    assert e.table.isRowHidden(3) and e.table.currentRow() == 4 and e._words_ok() == {str(e._row_edit_id(3))}


def test_ctrl_z_takes_back_that_the_words_are_right(e):   # noqa: F811
    show(e, "heard"); e.table.setCurrentCell(3, 3); e.right_next(); e.right_next(); assert len(e._words_ok()) == 2 and e.undo_btn.isEnabled()
    e.undo(); assert not e.table.isRowHidden(4) and e.table.currentRow() == 4 and e._words_ok() == {str(e._row_edit_id(3))}
    e.undo(); assert e._words_ok() == set() and not e.table.isRowHidden(3)
    show(e, "all"); e.table.setCurrentCell(12, 3); e._tick_selected(); show(e, "heard"); e.table.setCurrentCell(3, 3); e.right_next()
    e.undo(); assert e._words_ok() == set() and e._row_reviewed(12)      # the last step first
    e.undo(); assert not e._row_reviewed(12)


def test_the_window_leaves_lines_without_a_speaker_when_you_chose_that(e, monkeypatch):   # noqa: F811
    from app import line_voice as lv
    from app import review_windows as rw
    ids = [e._row_edit_id(r) for r in range(40)]; got = []
    e.speaker_map["SPEAKER_01"] = {"role": "Player", "player": "Kim"}; e.segments = e._read_rows()
    for s in e.segments[20:23]: s["speaker_id"] = ""
    e.segments[30]["speaker_id"] = "SPEAKER_01"; e._speaker_ids_cache = None; e._populate_speakers(); e._render_segments()
    found = lv.Found({ids[20]: ("Pat", 0.5), ids[30]: ("Pat", 0.5)}); found.people = {"pat", "kim"}
    monkeypatch.setattr(rw.VoiceMatchDialog, "__init__", lambda self, choose, *a, **k: (got.append({c["edit_id"] for c in choose(0.0)}), 1 / 0)[1])
    for short in (0, 1.0):
        monkeypatch.setattr("app.config.load_config", lambda short=short: {"diarization_short_unknown_seconds": short})
        e._voice_request = {"own": 1, "others": 1, "roles": {}}
        with pytest.raises(ZeroDivisionError): e._voices_finished({"found": found, "new": {}, "seconds": 1})
    assert got == [{ids[20], ids[30]}, {ids[30]}]
