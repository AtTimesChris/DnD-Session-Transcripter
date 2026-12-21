"""v2.83: less hand work: Said as from a list, Shift+click on Reviewed, keys in Missed speech, row heights in What happened,
Split at | without a question for one line, Play shown. Made-up names and lines only."""
import json
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox

from app.database import Database
from app.review_windows import MissedSpeechDialog
from app.transcript_editor import TranscriptEditor

PEOPLE = {"SPEAKER_00": {"role": "Player", "player": "Robin"}, "SPEAKER_01": {"role": "Player", "player": "Sam"}}


def seg(i, sid="SPEAKER_00", text=None, reviewed=False):
    return {"start": float(i * 10), "end": i * 10 + 5.0, "text": text or f"line number {i}", "speaker_id": sid, "_edit_id": f"e{i}", "speaker_confirmed": reviewed}


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def make(qt, tmp_path):
    made = []

    def build(segs, **kw):
        db = Database(str(tmp_path / "t.sqlite3"))
        run = {"id": "run", "recording_id": "r", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps(PEOPLE),
               "model_name": "m", "device": "cpu", "metadata_json": "{}", "text_content": ""}
        ed = TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db, **kw)
        ed.said = []; ed._notify = lambda t, *a, **k: ed.said.append(t)
        ed.show(); qt.processEvents(); made.append(ed)
        return ed
    yield build
    for ed in made:
        ed._discard_unsaved = True; ed._dirty = False; ed.close()


def reviewed(ed):
    return [ed._row_reviewed(r) for r in range(ed.table.rowCount())]


def click(ed, row, keys=Qt.NoModifier):
    QTest.mouseClick(ed._cw(row, 4), Qt.LeftButton, keys)


# ---- 1: Said as ---------------------------------------------------------------------------------------------------------
def choose(ed, row, kind):
    menu = ed._talk_menu(ed._cw(row, 6))
    next(a for a in menu.actions() if a.data() == kind and not a.isSeparator()).trigger()


def test_said_as_from_a_list(make):
    ed = make([seg(i) for i in range(5)])
    kinds = lambda: [ed._talk_choices().get(f"{i * 10:.2f}", "") for i in range(5)]
    menu = ed._talk_menu(ed._cw(1, 6))
    assert [a.data() for a in menu.actions() if not a.isSeparator()] == ["character", "npc", "narration", "table", "chat", ""]
    choose(ed, 1, "table")
    assert kinds() == ["", "table", "", "", ""]
    assert [a.data() for a in ed._talk_menu(ed._cw(1, 6)).actions() if a.isChecked()] == ["table"]
    ed.table.selectRow(2)
    ed.table.selectionModel().select(ed.table.model().index(3, 0), ed.table.selectionModel().SelectionFlag.Select | ed.table.selectionModel().SelectionFlag.Rows)
    choose(ed, 3, "chat")                                  # one of the selected lines: all of them
    assert kinds() == ["", "table", "chat", "chat", ""] and "2 lines" in ed.said[-1]
    choose(ed, 0, "npc")                                   # not one of them: only the clicked line
    assert kinds() == ["npc", "table", "chat", "chat", ""]
    choose(ed, 1, "")
    assert kinds() == ["npc", "", "chat", "chat", ""]
    ed._cw(4, 6).click()                                   # the left click still steps through the kinds
    assert kinds()[4] == "character"


def test_a_right_click_opens_the_list(make, qt, monkeypatch):
    ed = make([seg(0), seg(1)]); opened = []
    real = ed._talk_menu
    monkeypatch.setattr(ed, "_talk_menu", lambda b: (opened.append(b.property("edit_id")), real(b))[1])
    b = ed._cw(1, 6)
    b.customContextMenuRequested.emit(b.rect().center()); qt.processEvents()
    assert opened == ["e1"] and QApplication.activePopupWidget() is not None
    QApplication.activePopupWidget().close()


def test_a_real_right_click_keeps_the_selected_lines(make, qt):
    from PySide6.QtGui import QContextMenuEvent
    ed = make([seg(i) for i in range(4)]); m = ed.table.selectionModel()
    ed.table.selectRow(1); m.select(ed.table.model().index(2, 0), m.SelectionFlag.Select | m.SelectionFlag.Rows)
    b = ed._cw(2, 6); QTest.mouseClick(b, Qt.RightButton)
    assert sorted(i.row() for i in m.selectedRows()) == [1, 2]
    if QApplication.activePopupWidget() is None:           # the test click sends no menu event of its own
        QApplication.sendEvent(b, QContextMenuEvent(QContextMenuEvent.Mouse, b.rect().center(), b.mapToGlobal(b.rect().center())))
    menu = QApplication.activePopupWidget()
    next(a for a in menu.actions() if a.data() == "table").trigger(); menu.close()
    assert set(ed._talk_choices()) == {"10.00", "20.00"}


def test_ctrl_z_right_after_enter_split(make, qt):
    ed = make([seg(0, text="Yes | No"), seg(1)]); ed.activateWindow(); qt.processEvents()
    ed._cw(0, 3).setFocus(); QTest.keyClick(ed._cw(0, 3), Qt.Key_Return); qt.processEvents()
    assert ed.table.rowCount() == 3
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Z, Qt.ControlModifier); qt.processEvents()
    assert ed.table.rowCount() == 2


def test_the_list_leaves_selected_lines_a_filter_hides(make):
    ed = make([seg(0), seg(1, "SPEAKER_01"), seg(2)])
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_00"))
    ed.table.selectAll()
    choose(ed, 0, "table")
    assert set(ed._talk_choices()) == {"0.00", "20.00"}


# ---- 2: Shift+click on Reviewed -----------------------------------------------------------------------------------------
def test_shift_click_ticks_the_lines_between_as_one_step(make):
    ed = make([seg(0), seg(1), seg(2, ""), seg(3), seg(4), seg(5)])
    click(ed, 0); click(ed, 4, Qt.ShiftModifier)
    assert reviewed(ed) == [True, True, False, True, True, False]      # line 2 has no speaker
    assert "3 line(s)" in ed.said[-1] and "1 without a speaker" in ed.said[-1]
    ed.undo()
    assert reviewed(ed) == [True] + [False] * 5                        # the first click is its own step
    ed.redo()
    assert reviewed(ed) == [True, True, False, True, True, False]


def test_shift_click_unticks_and_goes_upwards(make):
    ed = make([seg(i, reviewed=True) for i in range(5)])
    click(ed, 4); click(ed, 1, Qt.ShiftModifier)
    assert reviewed(ed) == [True, False, False, False, False]
    ed.undo(); assert reviewed(ed) == [True, True, True, True, False]


def test_shift_click_on_a_line_ticked_already_keeps_it(make):
    ed = make([seg(0), seg(1), seg(2, reviewed=True)])
    click(ed, 0); click(ed, 2, Qt.ShiftModifier)
    assert reviewed(ed) == [True, True, True]


def test_shift_click_leaves_hidden_lines(make):
    ed = make([seg(0), seg(1, "SPEAKER_01"), seg(2), seg(3)])
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_00"))
    click(ed, 0); click(ed, 3, Qt.ShiftModifier)
    assert reviewed(ed) == [True, False, True, True]


def test_shift_click_with_nothing_to_start_from_is_an_ordinary_click(make):
    ed = make([seg(i) for i in range(4)])
    click(ed, 2, Qt.ShiftModifier)
    assert reviewed(ed) == [False, False, True, False]
    ed.undo()                                                          # the line it would start from is no longer ticked
    click(ed, 0, Qt.ShiftModifier)
    assert reviewed(ed) == [True, False, False, False]


def test_shift_click_over_lines_not_built_yet(make):
    ed = make([seg(i) for i in range(400)])
    assert ed.table.cellWidget(200, 4) is None
    click(ed, 0); click(ed, 399, Qt.ShiftModifier)
    assert all(reviewed(ed)) and ed._dirty and ed.table.cellWidget(200, 4) is None and ed._cw(200, 4).isChecked()
    ed.undo(); assert reviewed(ed).count(True) == 1


def test_it_is_in_the_tooltip_and_the_f1_list(make, monkeypatch):
    ed = make([seg(0)]); shown = []
    monkeypatch.setattr(QMessageBox, "setText", lambda self, t: shown.append(t))
    ed.show_shortcuts()
    assert "Shift+click" in shown[0] and "Shift+click" in ed._cw(0, 4).toolTip() and "Shift+click" in ed.table.horizontalHeaderItem(4).toolTip()


# ---- 3: keys in Missed speech -------------------------------------------------------------------------------------------
def heard(start, text):
    return {"start": float(start), "end": start + 1.0, "text": text, "group": "", "words": [], "little": True}


@pytest.fixture
def missed(qt):
    d = MissedSpeechDialog([heard(1, "one apple"), heard(20, "two pears"), heard(40, "three plums"), heard(60, "four figs")], str, str,
                           play=lambda a, b: d.played.append(a + 0.5))
    d.played, d.added, d.told, d.left = [], [], [], []
    d.add.connect(lambda x: d.added.append([h["text"] for h in x])); d.judged.connect(lambda a, o: d.told.append((len(a), len(o))))
    d.dropped.connect(lambda x: d.left.append(len(x)))
    d.show(); d.activateWindow(); qt.processEvents(); d.table.setFocus(); d.table.selectRow(1); qt.processEvents()
    yield d
    d.close()


def test_enter_adds_and_delete_drops_then_the_next_plays(missed):
    d = missed
    QTest.keyClick(d.table, Qt.Key_Return)
    assert d.added == [["two pears"]] and d.told == [(1, 0)] and d.left == [3] and d.played == [40.0]   # unticked, added all the same
    assert d.table.currentRow() == 1 and d._selected() == [1]
    QTest.keyClick(d.table, Qt.Key_Delete)
    assert [h["text"] for h in d.heard] == ["one apple", "four figs"] and d.told[-1] == (0, 1) and d.played[-1] == 60.0
    QTest.keyClick(d.table, Qt.Key_Enter)                  # the last line: on to the one before it
    assert d.added[-1] == ["four figs"] and d.played[-1] == 1.0
    QTest.keyClick(d.table, Qt.Key_Delete)
    assert d.heard == [] and len(d.played) == 3
    QTest.keyClick(d.table, Qt.Key_Delete); QTest.keyClick(d.table, Qt.Key_Return)      # an empty list
    assert len(d.added) == 2


def test_the_keys_in_a_cell_being_edited(missed, qt):
    d = missed
    d.table.setCurrentCell(1, 2); d.table.editItem(d.table.item(1, 2)); qt.processEvents()
    box = d.table.findChild(QLineEdit); box.setText("two pearsx"); box.setFocus(); box.setCursorPosition(9)
    QTest.keyClick(box, Qt.Key_Delete)
    assert box.text() == "two pears" and len(d.heard) == 4
    box.setText("two green pears"); QTest.keyClick(box, Qt.Key_Return); qt.processEvents()
    assert d.table.item(1, 2).text() == "two green pears" and d.added == [] and len(d.heard) == 4
    d.table.setFocus(); QTest.keyClick(d.table, Qt.Key_Return)
    assert d.added == [["two green pears"]]


def test_the_keys_are_on_the_buttons(missed):
    from PySide6.QtWidgets import QPushButton
    names = {b.text(): b for b in missed.findChildren(QPushButton)}
    names["Not needed (Delete)"].click()
    assert missed.told == [(0, 1)] and missed.played == [40.0]
    names["Add this line (Enter)"].click()
    assert missed.added == [["three plums"]]


def test_enter_goes_through_the_editors_check_and_the_memory(make, qt):
    from app import choice_memory as cm
    ed = make([seg(0, text="I open the red door"), seg(5)])
    d = ed._show_missed([heard(1, "the red door"), heard(20, "we go up the stairs")]); qt.processEvents()
    d.table.setFocus(); d.table.selectRow(0); QTest.keyClick(d.table, Qt.Key_Return)
    assert len(ed._read_rows()) == 2 and "Nothing added" in ed.said[-1]      # the transcript has it at that moment
    QTest.keyClick(d.table, Qt.Key_Return)
    assert [s["text"] for s in ed._read_rows()] == ["I open the red door", "we go up the stairs", "line number 5"]
    assert sum(v[0] for v in json.loads(ed.name_db.meta_get(cm.KEY)).values()) == 2
    d.close()


# ---- 4: What happened ---------------------------------------------------------------------------------------------------
def test_rows_have_no_empty_space(qt, tmp_path):
    from app.points_window import PointsDialog
    db = Database(str(tmp_path / "t.sqlite3"))
    with db.conn:
        db.conn.execute("PRAGMA foreign_keys=OFF")
    db.change_session_points("r", add=[{"start": float(i), "end": i + 1.0, "kind": "Did", "who": "Robin", "text": "Robin walks along the river and looks for the old mill. " * 6,
                                        "state": "kept", "source": "you", "touched": 1, "lines": []} for i in range(5)])
    d = PointsDialog(db, "r", lambda: {"segments": [], "who": str, "dm": set(), "entries": [], "rolls": [], "party": []})

    def fits():
        end = time.time() + 3
        while time.time() < end:
            qt.processEvents(); time.sleep(0.02)
            if not d._fit_timer.isActive() and all(d.table.rowHeight(r) == max(d.table.sizeHintForRow(r), d.table.verticalHeader().minimumSectionSize()) for r in range(5)):
                return True
        return False
    for r in range(5):
        d.table.setRowHeight(r, 400)                       # as measured while the column was narrow
    d.resize(2200, 600); d.show(); assert fits()
    wide = d.table.rowHeight(0)
    d.resize(1500, 600); assert fits() and d.table.rowHeight(0) > wide
    d.resize(2200, 600); assert fits() and d.table.rowHeight(0) == wide
    d.close()


# ---- 5: Split at | ------------------------------------------------------------------------------------------------------
def test_enter_splits_one_line_without_a_question(make, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (asked.append(a[2]), QMessageBox.No)[1])
    ed = make([seg(0, text="Okay then | {Sam} Hooray"), seg(1, text="Left | Right"), seg(2)])
    QTest.keyClick(ed._cw(0, 3), Qt.Key_Return)
    assert asked == [] and [s["text"] for s in ed._read_rows()] == ["Okay then", "Hooray", "Left | Right", "line number 2"]
    assert "Ctrl+Z" in ed.said[-1] and ed.table.currentRow() == 0 and ed._read_rows()[1]["speaker_id"] == "SPEAKER_01"
    ed.undo()
    assert [s["text"] for s in ed._read_rows()][0] == "Okay then | {Sam} Hooray" and ed.table.rowCount() == 3
    ed.split_markup()                                      # two lines: still asks, and No changes nothing
    assert len(asked) == 1 and "2 line(s)" in asked[0] and ed.table.rowCount() == 3


# ---- 6: Play shown ------------------------------------------------------------------------------------------------------
class Player:
    def __init__(self):
        self.at, self.stopped = [], 0

    def setPosition(self, ms): self.at.append(ms)
    def play(self): pass
    def pause(self): self.stopped += 1
    def stop(self): pass
    def duration(self): return 100000


@pytest.fixture
def playing(make, tmp_path, monkeypatch):
    sound = tmp_path / "a.wav"; sound.write_bytes(b"x")
    ed = make([seg(0), seg(1, "SPEAKER_01"), seg(2), seg(3, "SPEAKER_01"), seg(4)], audio_path=str(sound))
    ed.player.blockSignals(True); ed.real, ed.player = ed.player, Player()   # the made-up sound file cannot be played
    yield ed
    ed.player = ed.real


def test_play_shown_is_there_while_a_filter_is_on(playing):
    ed = playing
    assert ed.play_shown_btn.isHidden()
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_00")); assert ed.play_shown_btn.isVisible() and ed.play_shown_btn.isEnabled()
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("all")); assert ed.play_shown_btn.isHidden()


def test_only_the_shown_lines_play_and_it_stops_at_the_last(playing, qt):
    ed = playing
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_00")); ed.table.setCurrentCell(-1, -1)
    ed.play_shown_btn.click()
    for _ in range(3):
        ed._playback_position(ed.segment_stop_ms); end = time.time() + 1
        while ed.segment_stop_ms is None and time.time() < end:
            qt.processEvents(); time.sleep(0.01)
    assert ed.player.at == [0, 20000, 40000] and ed.player.stopped == 3 and ed.segment_stop_ms is None


def test_it_starts_at_the_selected_line_or_else_at_the_first(playing):
    ed = playing
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_01"))
    ed.table.setCurrentCell(2, 0); ed.play_shown_btn.click()
    assert ed.player.at == [30000] and ed._filtered_playback_queue == []
    ed.table.setCurrentCell(4, 0); ed.play_shown_btn.click()          # none left from there on
    assert ed.player.at == [30000, 10000]


def test_a_line_no_longer_shown_is_skipped_and_other_playing_ends_it(playing):
    ed = playing
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("SPEAKER_00")); ed.table.setCurrentCell(0, 0)
    ed.play_shown_btn.click(); ed.table.setRowHidden(2, True); ed._play_next_filtered_segment()
    assert ed.player.at == [0, 40000]
    ed.play_shown_btn.click(); ed._play_range(1.0, 2.0)
    assert ed._filtered_playback_queue == []
