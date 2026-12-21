"""v2.83: the windows are less cramped: the lines get most of the editor, the lower panel folds away with one button and
comes back with it, new first sizes even when old ones are saved, no button on show twice."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QSplitter, QVBoxLayout, QWidget

from app import window_state


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def saved(tmp_path):
    window_state.configure(tmp_path / "window_state.ini")
    yield
    window_state._settings = None


def _editor(tmp_path, app, lines=60, smap=None):
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": 2.0 * n, "end": 2.0 * n + 1, "text": f"Line {n}", "speaker_id": f"SPEAKER_0{n % 2}",
             "speaker_confirmed": n == 0} for n in range(lines)]
    smap = smap if smap is not None else {"SPEAKER_00": {"role": "DM", "player": "Pat"}, "SPEAKER_01": {"role": "Player", "player": "Robin"}}
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps(smap),
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path))
    ed.show(); ed.resize(1450, 900); _settle(app)
    return ed


def _settle(app):
    for _ in range(6):
        app.processEvents()


def _close(ed, app):
    ed._discard_unsaved = True; ed.reject(); _settle(app)


def _lines_shown(ed):
    height = ed.table.viewport().height()
    return sum(1 for r in range(ed.table.rowCount())
               if ed.table.rowViewportPosition(r) >= 0 and ed.table.rowViewportPosition(r) + ed.table.rowHeight(r) <= height)


def test_the_lines_get_most_of_the_editor(app, tmp_path, saved):
    ed = _editor(tmp_path, app)
    try:
        assert not ed._bottom_scroll.isVisibleTo(ed) and not ed.suggestion_box.isVisibleTo(ed)
        assert _lines_shown(ed) >= 15
        # the row that wrapped: speed, volume and the listening choice are beside the Show list now (that nothing wraps was
        # looked at in pictures: the off-screen letters are twice as wide)
        play = [ed.transport.itemAt(i).widget() for i in range(ed.transport.count())]
        assert not any(w in play for w in (ed.speed_slider, ed.volume_slider, ed.boost_combo))
    finally:
        _close(ed, app)


def test_one_button_folds_the_panel_and_brings_it_back(app, tmp_path, saved):
    ed = _editor(tmp_path, app)
    try:
        assert ed.panel_btn.text().startswith("▸ Show") and ed.panel_btn.isVisibleTo(ed)
        before = _lines_shown(ed)
        ed.panel_btn.click(); _settle(app)
        assert ed._bottom_scroll.isVisibleTo(ed) and ed.panel_btn.text().startswith("▾ Hide") and _lines_shown(ed) < before
        ed._left_split.setSizes([400, 330]); ed._panel_dragged()   # as if dragged
        height = ed._left_split.sizes()[1]
    finally:
        _close(ed, app)
    ed = _editor(tmp_path, app)   # open, at the height it was dragged to
    try:
        assert ed.panel_btn.isChecked() and ed._bottom_scroll.isVisibleTo(ed)
        assert abs(ed._left_split.sizes()[1] - height) <= 40
        ed.panel_btn.click(); _settle(app)
        assert not ed._bottom_scroll.isVisibleTo(ed) and _lines_shown(ed) == before
    finally:
        _close(ed, app)
    ed = _editor(tmp_path, app)
    try:
        assert not ed.panel_btn.isChecked() and not ed._bottom_scroll.isVisibleTo(ed)
    finally:
        _close(ed, app)


def test_the_button_says_when_a_speaker_is_not_mapped(app, tmp_path):
    ed = _editor(tmp_path, app, lines=4, smap={"SPEAKER_00": {"role": "Unknown"}, "SPEAKER_01": {"role": "Unknown"}})
    try:
        assert "not all speakers mapped" in ed.panel_btn.text()
    finally:
        _close(ed, app)


def test_no_button_is_there_twice(app, tmp_path):
    ed = _editor(tmp_path, app, lines=4)
    try:
        ed.panel_btn.click(); _settle(app)
        names = [b.text().split(" · ")[0].strip("🎲❝📜💡 …") for b in ed.findChildren(QPushButton) if b.isVisibleTo(ed) and b.text()]
        assert len(names) == len(set(names)), sorted(n for n in names if names.count(n) > 1)
        for name in ("Roll finder", "Suggested ranges", "Missed speech", "Review duplicates"):
            assert name in names
    finally:
        _close(ed, app)


def test_reviewed_speech_is_one_line_with_the_rest_in_the_tooltip(app, tmp_path):
    ed = _editor(tmp_path, app, lines=4)
    try:
        assert "Pat 0:01" in ed.coverage_label.text() and "Speaker 00" not in ed.coverage_label.text()
        assert "Speaker 00 — Pat 0:01" in ed.coverage_label.toolTip()
        ed.coverage_label.resize(80, 20)
        assert ed.coverage_label.shown_text().endswith("…") and "Robin" in ed.coverage_label.text()
    finally:
        _close(ed, app)


def _probe(width=500):
    d = QDialog(); d.resize(width, 300); lay = QVBoxLayout(d); s = QSplitter(); s.addWidget(QWidget()); s.addWidget(QWidget()); lay.addWidget(s)
    return d


def test_sizes_saved_for_the_old_layout_are_left_unused_once(app, saved):
    old = _probe(420); window_state.remember(old, "Probe"); old.show(); _settle(app); old.hide()
    new = _probe(640); window_state.remember(new, "Probe", layout=2); assert new.width() == 640   # not the saved 420
    new.show(); new.resize(580, 300); _settle(app); new.hide()
    again = _probe(640); window_state.remember(again, "Probe", layout=2); assert again.width() == 580   # from then on remembered


def test_a_first_size_never_exceeds_the_screen(app):
    d = QDialog(); window_state.fit_screen(d, 9000, 9000)
    room = app.primaryScreen().availableGeometry()
    assert d.width() <= room.width() and d.height() <= room.height()
