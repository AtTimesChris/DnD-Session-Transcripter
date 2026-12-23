"""v2.106: ✓ Right, next ▶: one click ticks the line, goes to the next one of the list and plays it; the lists of doubtful voices and of ticked lines
are walked whole. Made-up lines."""
import json

import pytest

from app import show_list
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)


@pytest.fixture
def e(ed, monkeypatch):   # noqa: F811
    ed.said, ed.played = [], []
    monkeypatch.setattr(ed, "_notify", lambda t, *a, **k: ed.said.append(t))
    real = ed.play_selected_segment; monkeypatch.setattr(ed, "play_selected_segment", lambda: ed.played.append(ed.table.currentRow()))
    assert real
    ed.right_next_btn.clicked.disconnect(); ed.right_next_btn.clicked.connect(ed.right_next)
    return ed


def show(e, mode):
    e.speaker_filter.setCurrentIndex(e.speaker_filter.findData(mode)); e.apply_speaker_filter()
    return [r for r in range(e.table.rowCount()) if not e.table.isRowHidden(r)]


def test_in_all_lines_it_ticks_goes_on_and_plays(e):
    e.table.setCurrentCell(12, 3); e.right_next_btn.click()   # lines 0 to 9 are Reviewed
    assert e._row_reviewed(12) and e.table.currentRow() == 13 and e.played == [13] and not e._row_reviewed(13)
    e.undo(); assert not e._row_reviewed(12)


def test_enter_in_a_field_never_ticks_a_line(e):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    assert not e.right_next_btn.autoDefault() and not e.right_next_btn.isDefault()
    e.table.setCurrentCell(12, 3); e._focus_find(); QTest.keyClick(e.find_edit, Qt.Key_Return); assert not e._row_reviewed(12)


def test_every_line_of_the_voice_list_is_reached(e):
    ids = [e._row_edit_id(r) for r in range(40)]; e._voice_cache = {i: ["Pat", 0.5] for i in ids[11:36]}
    rows = show(e, "voice"); assert rows == list(range(11, 36))
    groups = e._check_groups(); assert not {ids[r] for r in rows} <= groups["first"] | groups["next"]   # what Alt+J and Alt+Enter went by
    e.table.setCurrentCell(0, 3); e.right_next(); assert e.played == [11] and not e._row_reviewed(11)   # nothing chosen in this list yet: it only begins
    for _ in rows: e.right_next()
    assert all(e._row_reviewed(r) for r in rows) and e.played == rows and e.said[-1] == "No line left in this list."


def test_check_session_starts_at_the_first_voice(e):
    ids = [e._row_edit_id(r) for r in range(40)]; e._voice_cache = {i: ["Pat", 0.5] for i in ids[20:23]}
    for r in (20, 21, 22): e._set_row_text(r, "I think we should go over there now")
    e._check_go("voices", False); assert e.table.currentRow() == 20 and e.played == [20]


def test_words_as_heard_a_right_line_leaves_the_list(e):
    rows = show(e, "heard"); assert rows == list(range(10))
    e.table.setCurrentCell(3, 3); e.right_next()
    assert e.table.isRowHidden(3) and e.table.currentRow() == 4 and e.played == [4] and e._words_ok() == {str(e._row_edit_id(3))}
    assert show(e, "heard") == [r for r in rows if r != 3]
    e.table.setCurrentCell(9, 3); e.right_next(); assert e.table.currentRow() == 0   # from the last one round to the first
    for _ in range(8): e.right_next()
    assert show(e, "heard") == [] and e.said[-1] == "No line left in this list."


def test_the_next_keys_work_in_lists_of_ticked_lines(e):
    show(e, "heard"); e.table.setCurrentCell(2, 3)
    e.jump_unreviewed(); assert e.table.currentRow() == 3
    e.review_and_next(); assert e.table.currentRow() == 4 and e.table.isRowHidden(3)   # Ctrl+Enter did nothing here
    show(e, "all"); e.table.setCurrentCell(2, 3); e.jump_unreviewed(); assert e.table.currentRow() == 10   # elsewhere as before


def test_the_lists_named_exist():
    keys = {k for _h, rows in show_list.GROUPS for k, _l, _t in rows}
    assert set(show_list.WALKED) | set(show_list.TICKED) <= keys and not set(show_list.WALKED) & set(show_list.TICKED)
