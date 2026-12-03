"""v2.48: rows far off screen give their widgets back, so scrolling stays fast however far you go.
Recycling must never change what the transcript holds, mark it changed, or add an undo step."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QCoreApplication
from PySide6.QtWidgets import QApplication, QPlainTextEdit

import app.transcript_editor as te


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _editor(tmp_path, n=700):
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"  line {i} with words  ", "speaker_id": f"SPEAKER_0{i % 3}",
             "speaker_confirmed": i % 5 == 0, "confirmed_voice_sample": i % 7 == 0} for i in range(n)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1200, 800); ed.show()
    QApplication.processEvents()
    return ed


def _scroll_all(ed, app):
    sb = ed.table.verticalScrollBar()
    while sb.value() < sb.maximum():
        sb.setValue(min(sb.maximum(), sb.value() + max(1, sb.pageStep()))); ed._materialise_visible(); app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def _built(ed):
    return sum(1 for r in range(ed.table.rowCount()) if ed.table.cellWidget(r, 0) is not None)


def _close(ed):
    ed._discard_unsaved = True; ed.reject()


def test_rows_with_widgets_stay_few_and_values_do_not_change(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        before = ed._read_rows(); undo_depth = len(ed._undo_stack)
        _scroll_all(ed, app)
        assert _built(ed) <= te.MAX_BUILT_ROWS
        assert len(ed.table.findChildren(QPlainTextEdit)) <= te.MAX_BUILT_ROWS + 5   # really deleted, not just hidden
        after = ed._read_rows()
        assert [{k: v for k, v in s.items() if k != "words"} for s in after] == [{k: v for k, v in s.items() if k != "words"} for s in before]
        assert ed._dirty is False                       # recycling is not an edit
        ed._undo_capture(); assert len(ed._undo_stack) == undo_depth
    finally:
        _close(ed)


def test_an_edit_survives_its_row_being_recycled_and_rebuilt(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed._cw(3, 3).setPlainText("Changed by hand  ")
        ed._cw(3, 2).setCurrentIndex(ed._cw(3, 2).findData("SPEAKER_02"))
        ed._cw(3, 4).setChecked(False); ed._cw(3, 5).setChecked(True)
        ed._cw(3, 1).setText(te.fmt_time(7.25))
        ed.table.setCurrentCell(0, 0)
        _scroll_all(ed, app)
        assert ed.table.cellWidget(3, 0) is None        # recycled while far away
        seg = ed._row_segment(3)
        assert (seg["text"], seg["speaker_id"], seg["speaker_confirmed"], seg["confirmed_voice_sample"], seg["end"]) == \
               ("Changed by hand", "SPEAKER_02", False, True, 7.25)
        assert ed._staged_segment(3)["text"] == "Changed by hand  "   # kept as typed
        ed.table.scrollToTop(); ed._materialise_visible(); app.processEvents()
        assert ed._cw(3, 3).toPlainText() == "Changed by hand  " and ed._cw(3, 2).currentData() == "SPEAKER_02"
        assert ed._cw(0, 3).styleSheet() == te.REVIEWED_TINT   # rebuilt rows get their Reviewed tint back
    finally:
        _close(ed)


def test_selected_typing_and_half_typed_rows_are_never_recycled(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.table.setCurrentCell(2, 3)
        ed._cw(5, 0).setText("12:x")                      # a half-typed time cannot be read: the row keeps its widgets
        assert ed._unbuild_row(2) is False and ed._unbuild_row(5) is False
        ed._end_capture_row = 8; ed._cw(8, 0)
        assert ed._unbuild_row(8) is False
        ed._end_capture_row = None
        ed._cw(9, 3).setFocus(); app.processEvents()
        if QApplication.focusWidget() is ed.table.cellWidget(9, 3):
            assert ed._unbuild_row(9) is False
        assert ed._unbuild_row(12) is True and ed.table.cellWidget(12, 0) is None
    finally:
        ed._cw(5, 0).setText(te.fmt_time(10.0)); _close(ed)


def test_recycled_rows_keep_their_height_so_the_view_does_not_jump(app, tmp_path):
    ed = _editor(tmp_path, n=50)
    try:
        ed._cw(20, 0); ed.table.setRowHeight(20, 133)
        assert ed._unbuild_row(20) is True
        assert ed.table.rowHeight(20) == 133
    finally:
        _close(ed)


def test_speaker_list_registry_drops_recycled_combos(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        _scroll_all(ed, app)
        live = {id(c) for combos in ed._speaker_combo_widgets.values() for c in combos}
        built = {id(ed.table.cellWidget(r, 2)) for r in range(ed.table.rowCount()) if ed.table.cellWidget(r, 2) is not None}
        assert live <= built   # no deleted lists left behind to update
    finally:
        _close(ed)
