"""v2.47: Shift+> / Shift+< speed, note bar at the bottom of every window, colour schemes and speaker symbols,
one processing path with menus and right-click, Progress column, drag and drop, editor visuals, install check."""
import copy
import json
import logging
import os
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, QMimeData, QUrl, QPoint
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel

from app import notices, theme


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _editor(tmp_path, n=4):
    from app.transcript_editor import TranscriptEditor
    segs = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}", "speaker_id": f"SPEAKER_0{i % 2}", "speaker_confirmed": False}
            for i in range(n)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    return TranscriptEditor(run, backup_dir=str(tmp_path))


def _close(ed):
    ed._discard_unsaved = True; ed.reject()


# ---- speed keys ----
def test_shift_greater_and_less_change_speed_even_while_typing(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.show(); ed.table.setCurrentCell(0, 3)
        text = ed._cw(0, 3); text.setFocus(); app.processEvents()
        start = ed.speed_slider.value(); before = text.toPlainText()
        QTest.keyClick(text, Qt.Key_Greater, Qt.ShiftModifier, ); app.processEvents()
        assert ed.speed_slider.value() == start + 1          # 0.25x faster
        QTest.keyClick(text, Qt.Key_Less, Qt.ShiftModifier); QTest.keyClick(text, Qt.Key_Less, Qt.ShiftModifier); app.processEvents()
        assert ed.speed_slider.value() == start - 1
        assert text.toPlainText() == before                  # > and < are not typed into the line
    finally:
        _close(ed)


# ---- note bar ----
def test_note_shows_at_the_bottom_of_every_open_window(app):
    a, b = QDialog(), QDialog()
    for d, title in ((a, "Editor"), (b, "Roll finder")):
        QVBoxLayout(d).addWidget(QLabel("content")); d.setWindowTitle(title); notices.attach(d); d.show()
    notices.notify("Select a segment first.", a)
    bar_a, bar_b = notices.bar_of(a), notices.bar_of(b)
    assert bar_a.isVisible() and bar_a.text() == "Select a segment first."
    assert bar_b.isVisible() and bar_b.text() == "Editor: Select a segment first."   # says where it came from
    assert a.layout().itemAt(a.layout().count() - 1).widget() is bar_a                # at the bottom
    assert bar_a._timer.interval() == notices.SHOW_MS == 12000
    a.close(); b.close()


def test_hidden_windows_do_not_get_the_note(app):
    a, b = QDialog(), QDialog()
    for d in (a, b): QVBoxLayout(d); notices.attach(d)
    a.show(); notices.notify("x", a)
    assert not notices.bar_of(b).isVisible()
    a.close()


# ---- colours ----
def test_every_scheme_has_distinct_colours_and_symbols_are_unique():
    for key, (_name, _about, colours) in theme.SPEAKER_SCHEMES.items():
        assert len(colours) == len(set(c.lower() for c in colours)) == 8, key
    assert len(set(theme.SPEAKER_SYMBOLS)) == len(theme.SPEAKER_SYMBOLS)


def test_blue_yellow_scheme_has_no_red_green_or_brown_hues():
    import colorsys
    for colour in theme.SPEAKER_SCHEMES["blue_yellow"][2]:
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if s < 0.15 or l < 0.15 or l > 0.92: continue        # greys, black, white
        hue = h * 360
        assert not (0 <= hue < 35 or 75 < hue < 170), (colour, hue)   # reds, oranges/browns, greens


def test_speaker_symbols_follow_the_setting(app, tmp_path):
    theme.configure({"speaker_colours": "blue_yellow", "speaker_symbols": True})
    try:
        ids = ["SPEAKER_00", "SPEAKER_01"]
        assert theme.speaker_symbol("SPEAKER_01", ids) == theme.SPEAKER_SYMBOLS[1]
        assert theme.speaker_colour("SPEAKER_00", ids) == theme.SPEAKER_SCHEMES["blue_yellow"][2][0]
        ed = _editor(tmp_path)
        try:
            assert ed._speaker_label("SPEAKER_00").startswith("● ")
        finally:
            _close(ed)
        theme.configure({"speaker_symbols": False})
        assert theme.speaker_symbol("SPEAKER_01", ids) == ""
        theme.configure({"speaker_colours": "nonsense"})
        assert theme._state["scheme"] == "okabe_ito"          # an unknown name never breaks the editor
    finally:
        theme.configure({})


def test_colours_dialog_saves_to_config(app, monkeypatch):
    from app.colours_dialog import ColoursDialog
    import app.config as cfgmod
    saved = {}
    monkeypatch.setattr(cfgmod, "save_config", lambda c: saved.update(c))
    config = {"app_theme": "system", "speaker_colours": "okabe_ito", "speaker_symbols": True}
    dlg = ColoursDialog(config)
    dlg.group.button(2).setChecked(True); dlg.symbols.setChecked(False); dlg.theme_combo.setCurrentIndex(2)
    dlg.accept()
    assert config["speaker_colours"] == "tol_bright" and config["speaker_symbols"] is False and config["app_theme"] == "dark"
    assert saved["speaker_colours"] == "tol_bright"
    theme.configure({}); theme.apply_app_theme(QApplication.instance(), "system")


# ---- editor visuals ----
def test_reviewed_lines_are_tinted_and_counted(app, tmp_path):
    from app.transcript_editor import REVIEWED_TINT
    ed = _editor(tmp_path)
    try:
        ed._cw(1, 4).setChecked(True)
        assert ed._cw(1, 3).styleSheet() == REVIEWED_TINT and ed._cw(0, 3).styleSheet() == ""
        ed._update_coverage()
        assert ed.review_bar.value() == 1 and ed.review_bar.maximum() == 4
        assert ed.table.horizontalHeaderItem(4).text() == "Reviewed"
        assert ed._cw(1, 4).text() == ""                      # the header names it, not every row
    finally:
        _close(ed)


# ---- main window ----
@pytest.fixture
def window(app, tmp_path):
    from app.config import load_config
    from app.database import Database
    from app.main_window import MainWindow
    cfg = copy.deepcopy(load_config()); theme.configure(cfg)
    db = Database(str(tmp_path / "probe.sqlite3")); db.create_campaign("Probe")
    w = MainWindow(db, cfg, logging.getLogger("probe")); w.show(); app.processEvents()
    yield w, db, tmp_path
    w._queue_running = False; w.hide(); db.close()


def _wav(path):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * 1600)
    return path


def test_menus_cover_the_moved_buttons(window):
    w, _db, _ = window
    titles = [a.text() for a in w.menuBar().actions()]
    assert titles == ["&File", "&Campaign", "&Recording", "&Transcript", "&Queue", "&View", "&Help"]
    moved = (w.recover_checkpoint_btn, w.delete_version_btn, w.diarize_btn, w.import_review_btn, w.last_recheck_btn,
             w.learn_edits_btn, w.reference_btn, w.scan_vault_btn, w.move_up_btn, w.move_down_btn, w.sort_name_btn, w.delete_recording_btn)
    in_menus = set(w._action_buttons.values())
    for b in moved:
        assert not b.isVisibleTo(w) and b in in_menus, b.text()
    w._sync_action_states()
    for act, b in w._action_buttons.items():
        assert act.isEnabled() == b.isEnabled()


def test_empty_hint_drop_import_and_progress(window, app):
    from app.main_window import COL_TITLE, COL_SPEAKERS   # v2.66: the Progress column became three progress bars
    w, _db, tmp = window
    w.current_campaign_id = None; w._rebuild_recordings()
    assert "create a campaign" in w.empty_hint.text()
    w.campaign_list.setCurrentRow(-1); w.campaign_list.setCurrentRow(0); app.processEvents()
    assert "No recordings yet" in w.empty_hint.text()
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(_wav(tmp / "Session 1.wav"))), QUrl.fromLocalFile(str(tmp / "notes.txt"))])
    w.dropEvent(QDropEvent(QPoint(5, 5).toPointF(), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)); app.processEvents()
    assert w.recording_table.rowCount() == 1 and not w.empty_hint.isVisible()   # the .txt was not imported
    assert w.recording_table.item(0, COL_TITLE).text() == "Session 1"
    assert w.recording_table.cellWidget(0, COL_SPEAKERS).bar.format() == "not transcribed"


def test_transcribe_queues_and_starts_when_idle(window, app):
    w, db, tmp = window
    w.campaign_list.setCurrentRow(0); app.processEvents()
    w._import_paths([str(_wav(tmp / "Session 2.wav"))]); w.recording_table.selectRow(0); app.processEvents()
    started = []
    w.transcribe_selected = lambda **k: started.append(True)       # Whisper itself is not run in tests
    w.process_selected("both")
    assert started == [True]
    assert sorted(t["task_type"] for t in db.queued_processing_tasks(True)) == ["diarize", "transcribe"]


def test_transcribe_waits_for_a_running_task(window, app):
    w, db, tmp = window
    w.campaign_list.setCurrentRow(0); app.processEvents()
    w._import_paths([str(_wav(tmp / "Session 3.wav"))]); w.recording_table.selectRow(0); app.processEvents()
    w._audio_worker_running = lambda: True
    w.process_selected("transcribe")
    assert w._start_queue_when_idle and not w._queue_running
    assert "starts by itself" in notices.bar_of(w).text()


def test_progress_text_steps():
    from app.main_window import MainWindow
    assert MainWindow._progress_text({"segments": 10, "reviewed": 0, "has_speakers": False})[0].endswith("Identify speakers")
    assert MainWindow._progress_text({"segments": 10, "reviewed": 4, "has_speakers": True})[0].endswith("40% reviewed")
    assert MainWindow._progress_text({"segments": 10, "reviewed": 10, "has_speakers": True})[0].endswith("All reviewed")


# ---- install ----
def test_install_check_lists_every_main_package_and_pytest_is_required():
    from app.install_check import REQUIRED_MODULES, missing_modules
    from pathlib import Path
    req = (Path(__file__).resolve().parent.parent / "requirements.txt").read_text(encoding="utf-8")
    assert "pytest" in req and "pytest" in REQUIRED_MODULES
    assert missing_modules(["json", "surely_not_a_module_xyz"]) and missing_modules(["json"]) == []
    bat = (Path(__file__).resolve().parent.parent / "RUN_TESTS.bat").read_bytes()
    assert b"\r\n" in bat and b"/dev/null" not in bat
