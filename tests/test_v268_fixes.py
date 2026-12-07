"""v2.68: fixes from the v2.66 / v2.67 screen tests (the busy window that stayed, fold titles, rows as tall as their
text, two rolls added on one ask, sorting the session list, Add roll's line lists). Made-up names only."""
import json

import pytest

from app.session_list import GAP_PROGRESS_KEY, ROLL_PROGRESS_KEY, natural_key, sort_sessions, sort_value
from app.transcript_editor import TEXT_ROW_MAX, text_row_height


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_a_row_is_as_tall_as_its_lines():
    one, five = text_row_height(1, 16), text_row_height(5, 16)
    assert one == 30 and five >= 5 * 16 and five > one
    assert text_row_height(200, 16) == TEXT_ROW_MAX and text_row_height(0, 16) == 30


def test_busy_window_does_not_appear_after_quick_work(app):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QProgressDialog, QWidget
    from app.background import run_blocking_in_thread
    parent = QWidget(); parent.show()
    assert run_blocking_in_thread(lambda: 7, parent=parent, label="v268 probe") == 7
    loop = QEventLoop(); QTimer.singleShot(450, loop.quit); loop.exec()   # past the dialog's own 300 ms timer
    assert not [d for d in app.topLevelWidgets() if isinstance(d, QProgressDialog) and d.isVisible() and d.labelText() == "v268 probe"]
    parent.close()


def test_fold_title_spans_the_box_and_folds_on_a_click(app):
    from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy
    from app.fold_box import FoldBox
    box = FoldBox("Segments", QLabel("inside"))
    assert isinstance(box.header, QPushButton) and box.header.sizePolicy().horizontalPolicy() == QSizePolicy.Expanding
    assert "window-text" in box.header.styleSheet() and ":checked" in box.header.styleSheet()
    assert box.is_open() and box.header.text().startswith("▾")
    box.header.click()
    assert not box.is_open() and box.header.text().startswith("▸")


def test_two_rolls_added_on_one_ask_keep_their_own_result(app):
    from tests.test_v263_manual import _dialog, seg, DM
    segs = [seg(10, DM, "Both of you give me a check.", i="a"), seg(13, "s1", "We have another drink.", i="b"),
            seg(15, "s1", "Fine.", i="c"), seg(17, "s2", "Oh no.", i="d"), seg(19, DM, "You pass out.", i="e")]

    def added(who, roll, result, outcome, start):
        return json.dumps({"check": "CON check", "who": who, "total": None, "outcome": outcome, "note": "a drink",
                           "start": start, "end": start + 1, "edit_id": roll, "text": "x",
                           "lines": {"ask": "a", "intent": "b", "roll": roll, "result": result}})
    d = _dialog(segs, {("added|1", "added"): added("Mira", "c", "c", "pass", 15),
                       ("added|2", "added"): added("Tov", "d", "e", "fail", 17)})
    rolls = [x for x in d.all_rows if x["type"] == "roll"]
    assert {(x["character"], x["outcome"]) for x in rolls} == {("Mira", "pass"), ("Tov", "fail")}
    assert len({x["key"] for x in rolls}) == 2
    d.close()


def test_session_list_sorts_by_a_column():
    recs = [{"id": 1, "filename": "Session 10.m4a", "display_title": "", "played_on": "2026-03-01", "file_modified": "",
             "file_size": 30, "imported_at": "2026-05-01T10:00:00"},
            {"id": 2, "filename": "Session 2.m4a", "display_title": "", "played_on": "", "file_modified": "",
             "file_size": 10, "imported_at": "2026-05-02T10:00:00"},
            {"id": 3, "filename": "Session 3.m4a", "display_title": "", "played_on": "2026-01-15", "file_modified": "",
             "file_size": 20, "imported_at": "2026-05-03T10:00:00"}]
    ids = lambda rows: [r["id"] for r in rows]
    assert natural_key("Session 2") < natural_key("Session 10")
    assert ids(sort_sessions(recs, "title")) == [2, 3, 1]
    assert ids(sort_sessions(recs, "played")) == [3, 1, 2] and ids(sort_sessions(recs, "played", True)) == [1, 3, 2]   # no date: last
    assert ids(sort_sessions(recs, "size", True)) == [1, 3, 2]
    runs = {1: {"id": "r1", "segments": 10, "reviewed": 5}, 2: {"id": "r2", "segments": 10, "reviewed": 10}, 3: None}
    meta = {ROLL_PROGRESS_KEY.format("r1"): json.dumps({"pct": 80}), GAP_PROGRESS_KEY.format("r2"): json.dumps({"checked": 1, "total": 4})}
    run_of = lambda rec: runs[rec["id"]]
    assert ids(sort_sessions(recs, "speakers", True, run_of, meta)) == [2, 1, 3]
    assert ids(sort_sessions(recs, "rolls", False, run_of, meta)) == [1, 2, 3]
    assert sort_value("gaps", recs[1], runs[2], meta) == 25 and sort_value("gaps", recs[0], runs[1], meta) is None


def test_add_roll_line_lists_show_more_of_the_line(app):
    from app.roll_finder_dialog import LINE_LABEL, LineCombo
    assert LINE_LABEL >= 120
    c = LineCombo(lambda: "b")
    c.addItem("—", ""); c.addItem("first", "a"); c.addItem("second", "b")
    assert c.findData("b") == 2 and not c.currentData()


def test_a_long_line_gets_a_taller_row_in_the_editor(app, tmp_path):
    from PySide6.QtCore import QEventLoop, QTimer
    from app import transcript_editor as te
    long_text = " ".join(["the party walks on through the marsh and talks about the plan"] * 14)
    segs = [{"start": 0.0, "end": 2.0, "text": "Short.", "speaker_id": "SPEAKER_00"},
            {"start": 2.0, "end": 30.0, "text": long_text, "speaker_id": "SPEAKER_01"}]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(2400, 800); ed.show()
    try:
        ed._materialise_visible()
        loop = QEventLoop(); QTimer.singleShot(250, loop.quit); loop.exec()
        short, tall = ed.table.rowHeight(0), ed.table.rowHeight(1)
        assert short <= 40 and tall >= 3 * short
        editor = ed.table.cellWidget(1, 3)
        assert editor.verticalScrollBar().maximum() == 0      # the whole line shows: nothing to scroll inside the row
    finally:
        ed.mark_saved() if hasattr(ed, "mark_saved") else None
        ed.close()
