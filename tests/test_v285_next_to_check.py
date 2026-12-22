"""v2.85 (N71): Alt+J goes to the next line whose words are most likely wrong; Alt+Enter ticks the line first. Made-up lines."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import window_state


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ed(app, tmp_path, monkeypatch):
    from test_v264_usability import _editor
    window_state.configure(tmp_path / "window_state.ini")
    sure = [.99, .30, .98, .97, .20, .99, .96, .60, .98, .97]                 # check first: 1, 4 and 7; check next: 6 and 3 or 9
    segs = [{"start": n * 2.0, "end": n * 2.0 + 1, "text": f"hello there line {n}", "speaker_id": "SPEAKER_00", "speaker_confirmed": False,
             "words": [{"word": "hello", "probability": .99}, {"word": "there", "probability": p}, {"word": "line", "probability": .99}]}
            for n, p in enumerate(sure)]
    ed = _editor(tmp_path, segs); ed.played, ed.said = [], []
    monkeypatch.setattr(ed, "play_selected_segment", lambda: ed.played.append(ed._selected_row()))
    monkeypatch.setattr(ed, "_notify", lambda text, *a, **k: ed.said.append(text))
    ed.show(); QTest.qWaitForWindowExposed(ed); ed.table.setCurrentCell(0, 3); app.processEvents()
    yield ed
    ed._discard_unsaved = True; ed.reject(); window_state._settings = None


def _press(ed, key, mod=Qt.AltModifier):
    QTest.keyClick(QApplication.focusWidget() or ed, key, mod); QApplication.processEvents()


def _ticked(ed):
    return [r for r in range(ed.table.rowCount()) if ed._row_reviewed(r)]


def test_the_key_walks_the_doubtful_lines_and_plays_them(ed):
    before = ed._read_rows()
    _press(ed, Qt.Key_J); _press(ed, Qt.Key_J); _press(ed, Qt.Key_J); _press(ed, Qt.Key_J)
    assert ed.played == [1, 4, 7, 1]                                         # in the order of the session, then from the top again
    assert "3 left of ① Check first" in ed.said[0]
    box = ed._cw(1, 3)
    assert box.hasFocus() and box.textCursor().position() == len("hello ")   # before the least sure word, nothing selected
    assert not box.textCursor().hasSelection() and ed._read_rows() == before
    assert not any(ed.table.isRowHidden(r) for r in range(10))               # the lines around it stay in sight


def test_alt_enter_ticks_and_goes_on_one_undo_each(ed):
    _press(ed, Qt.Key_J); _press(ed, Qt.Key_Return); _press(ed, Qt.Key_Return)
    assert _ticked(ed) == [1, 4] and ed.played == [1, 4, 7]
    _press(ed, Qt.Key_Z, Qt.ControlModifier)
    assert _ticked(ed) == [1]
    _press(ed, Qt.Key_Z, Qt.ControlModifier)
    assert _ticked(ed) == []


def test_then_check_next_and_then_nothing(ed):
    for _ in range(3):
        ed.next_to_check(); ed._tick_selected()
    ed.next_to_check()
    assert "② Check next" in ed.said[-1]
    for r in range(10):
        ed._cw(r, 4).setChecked(True)
    played = list(ed.played); ed.next_to_check()
    assert ed.said[-1].startswith("No line left") and ed.played == played


def test_only_the_lines_shown(ed):
    for r in (1, 4):
        ed.table.setRowHidden(r, True)
    ed.next_to_check()
    assert ed.played == [7] and "1 left" in ed.said[0]


def test_an_edited_line_is_not_offered(ed):
    ed._set_row_text(1, "hello bear line 1"); ed.next_to_check()
    assert ed.played == [4]


def test_ctrl_enter_still_goes_to_the_next_line_not_reviewed(ed):
    ed.review_and_next()
    assert _ticked(ed) == [0] and ed._selected_row() == 1 and ed.played == []


def test_ctrl_z_after_ctrl_enter_takes_the_tick_back(ed):
    """The text box of the line you land on took the key, though nothing was typed in it."""
    _press(ed, Qt.Key_Return, Qt.ControlModifier); _press(ed, Qt.Key_Return, Qt.ControlModifier)
    assert _ticked(ed) == [0, 1] and QApplication.focusWidget() is ed._cw(2, 3)
    _press(ed, Qt.Key_Z, Qt.ControlModifier)
    assert _ticked(ed) == [0]
    _press(ed, Qt.Key_Y, Qt.ControlModifier)
    assert _ticked(ed) == [0, 1]


def test_ctrl_z_in_a_line_you_typed_in_is_for_the_typing(ed):
    _press(ed, Qt.Key_Return, Qt.ControlModifier)
    box = ed._cw(1, 3); box.setFocus(); QTest.keyClicks(box, "ab")
    assert "ab" in ed._row_text(1)
    _press(ed, Qt.Key_Z, Qt.ControlModifier)
    assert ed._row_text(1) == "hello there line 1" and _ticked(ed) == [0]     # the typing only
    _press(ed, Qt.Key_Z, Qt.ControlModifier)
    assert _ticked(ed) == [0]                                                  # and pressing on does not go further back unseen


def test_with_keys_follow_the_sound_the_line_heard_is_ticked_and_the_cursor_is_in_the_next(ed):
    ed.ear_box.setChecked(True); ed.table.setFocus()                          # as after a click on the switch: not in a text
    ed._ear.row = 2; ed._ear_sel = ed._selected_id()                          # line 2 was heard last, line 0 is selected
    assert ed._key_row() == 2
    _press(ed, Qt.Key_Return)
    assert _ticked(ed) == [2] and ed._selected_row() == 4 and ed.played == [4]
    box = ed._cw(4, 3)
    assert box.hasFocus() and box.textCursor().position() == len("hello ") and not ed._typing()
    ed.ear_box.setChecked(False)
