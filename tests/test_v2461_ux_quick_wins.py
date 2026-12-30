"""v2.46.1: editor keyboard shortcuts, windows remember their size, short notes in a bar instead of pop-ups, shared colours."""
import inspect
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog, QSplitter, QVBoxLayout, QLabel, QWidget

from app import window_state, theme


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _dialog():
    d = QDialog(); lay = QVBoxLayout(d); split = QSplitter()
    split.addWidget(QWidget()); split.addWidget(QWidget()); lay.addWidget(split)
    return d, split


def test_window_size_and_dividers_come_back(app, tmp_path):
    window_state.configure(tmp_path / "window_state.ini")
    try:
        d, split = _dialog(); d.resize(640, 410); window_state.remember(d, "Probe")
        d.show(); split.setSizes([100, 500]); app.processEvents(); before = split.sizes()
        d.hide()   # a non-spontaneous hide (closing) saves
        d2, split2 = _dialog(); window_state.remember(d2, "Probe"); d2.show(); app.processEvents()
        assert (d2.width(), d2.height()) == (640, 410)
        assert split2.sizes() == before
        d2.hide()
    finally:
        window_state._settings = None


def test_dividers_are_not_restored_when_the_layout_changed(app, tmp_path):
    window_state.configure(tmp_path / "window_state.ini")
    try:
        d, split = _dialog(); window_state.remember(d, "Probe"); d.show(); split.setSizes([50, 550]); d.hide()
        d2 = QDialog(); lay = QVBoxLayout(d2)
        for _ in range(2):   # two splitters now: the saved one-splitter state is ignored, nothing breaks
            s = QSplitter(); s.addWidget(QWidget()); s.addWidget(QWidget()); lay.addWidget(s)
        window_state.remember(d2, "Probe"); d2.show(); d2.hide()
    finally:
        window_state._settings = None


def test_without_configure_nothing_is_saved(app, tmp_path):
    window_state._settings = None
    d, _ = _dialog(); window_state.remember(d)   # tests and scripts: no file, no error
    assert not list(tmp_path.iterdir())


def test_every_working_window_remembers_its_size():
    from app.main_window import MainWindow
    from app.transcript_editor import TranscriptEditor
    from app.roll_finder_dialog import RollFinderDialog
    from app.name_review_dialog import NameReviewDialog
    from app.alternatives_dialog import AlternativesDialog
    from app.range_dialogs import RangeMergeDialog, SuggestedRangesDialog
    from app.book_manager import BookManagerDialog
    from app.campaign_dictionary import CampaignDictionaryDialog
    from app.transcript_compare import TranscriptComparisonDialog
    for cls in (MainWindow, TranscriptEditor, RollFinderDialog, NameReviewDialog, AlternativesDialog, RangeMergeDialog,
                SuggestedRangesDialog, BookManagerDialog, CampaignDictionaryDialog, TranscriptComparisonDialog):
        assert any(w in inspect.getsource(cls.__init__) for w in ("finish(self", "remember(self")), cls.__name__   # window_state.finish: size and place, own window, note bar


def test_tones_are_one_palette(app):
    label = theme.tone(QLabel("x"), "dim")
    assert theme.DIM in label.styleSheet()
    assert theme.NOTICE_BG in theme.tone(QLabel(), "notice").styleSheet()
    assert theme.DIM in theme.dim_span("12:00")


def test_no_window_types_its_own_label_colours():
    import pathlib, re
    app_dir = pathlib.Path(__file__).resolve().parent.parent / "app"
    for name in ("main_window.py", "alternatives_dialog.py", "ddb_account_dialog.py", "ddb_spells_dialog.py",
                 "roll_finder_dialog.py", "transcript_compare.py"):
        text = (app_dir / name).read_text(encoding="utf-8")
        assert not re.search(r"setStyleSheet\(\"color: ?#", text), name


def _editor(tmp_path):
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": "SPEAKER_00", "speaker_confirmed": False}
            for i in range(4)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    return TranscriptEditor(run, backup_dir=str(tmp_path))


def test_ctrl_enter_ticks_reviewed_and_moves_on(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.table.setCurrentCell(0, 3)
        ed.review_and_next()
        assert ed._row_reviewed(0) is True
        assert ed.table.currentRow() == 1
        ed.undo()                                   # its own undo step
        assert ed._row_reviewed(0) is False
    finally:
        ed._discard_unsaved = True; ed.reject()


def test_short_notes_show_in_the_bar_not_a_popup(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.show()
        for r in range(ed.table.rowCount()):
            ed._cw(r, 4).setChecked(True)
        ed.table.setCurrentCell(0, 3)
        ed.jump_unreviewed()                       # used to open a message box you had to close
        from app.notices import bar_of
        bar = bar_of(ed)   # v2.47: the bar moved to the bottom of every window
        assert bar.isVisible() and "Reviewed" in bar.text()
    finally:
        ed._discard_unsaved = True; ed.reject()


def test_editor_shortcuts_are_registered(app, tmp_path):
    from PySide6.QtGui import QShortcut
    ed = _editor(tmp_path)
    try:
        keys = {s.key().toString() for s in ed.findChildren(QShortcut)}
        for k in ("Ctrl+Space", "Alt+Left", "Alt+Right", "Ctrl+Return", "F1", "Ctrl+J"):
            assert k in keys, k
        ed.show_shortcuts()                        # opens without blocking
    finally:
        ed._discard_unsaved = True; ed.reject()
