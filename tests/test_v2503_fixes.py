"""v2.50.3: Bladesong for a whole fight, a spell named in full, bad times, dropdown pointer, Reviewed cell."""
import pytest
from PySide6.QtCore import QPoint, Qt, QEvent, QPointF
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QComboBox


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _said(*lines):
    return [{"start": float(t), "text": text} for t, text in lines]


def test_bladesong_lasts_a_long_fight():
    from app.roll_finder import bladesong_said
    segs = _said((100, "I start my bladesong"))
    fights = [100 + 600 * i for i in range(1, 7)]       # an hour of play, never more than 10 minutes quiet
    assert bladesong_said(segs, fights, set(), 3700, 3705) == 100
    assert bladesong_said(segs, [200], set(), 1500, 1505) is None            # 21 minutes with nothing: that fight ended
    assert bladesong_said(segs, [200, 900], {900}, 950, 955) is None         # initiative again after a quiet stretch
    assert bladesong_said(segs, [110], {110}, 200, 205) == 100               # initiative right after saying it


@pytest.mark.parametrize("line", ["And the fight is over.", "My bladesong drops.", "I end the blade song",
                                  "We take a short rest", "You're out of combat now"])
def test_bladesong_stops_when_said(line):
    from app.roll_finder import bladesong_said
    segs = _said((100, "Bladesong!"), (200, line))
    assert bladesong_said(segs, [150, 300], set(), 400, 405) is None
    assert bladesong_said(segs, [150], set(), 180, 185) == 100


def test_a_spell_named_in_full_is_the_only_one():
    from app.roll_finder import spell_cast
    summary = {"spells": ["Divine Favor", "Divine Smite"]}
    assert spell_cast(summary, "Divine Smite")["names"] == ["Divine Smite"]
    assert spell_cast(summary, "something divine happens, I cast it")["names"] == ["Divine Favor", "Divine Smite"]


def test_stray_characters_in_a_time_are_offered_cleaned():
    from app.transcript_editor import clean_time
    assert clean_time("01:33:45.200,") == "01:33:45.200"
    assert clean_time("01:33:45,200") == "01:33:45.200"
    assert clean_time(" 45.2. ") == "45.2"
    assert clean_time("01:33:45.200") is None and clean_time("banana") is None


def test_clicking_anywhere_in_the_cell_ticks_reviewed(app):
    from PySide6.QtTest import QTest
    from app.transcript_editor import CellCheckBox
    box = CellCheckBox(); box.resize(105, 48); box.show()
    QTest.mouseClick(box, Qt.LeftButton, Qt.NoModifier, QPoint(90, 40))
    assert box.isChecked()
    box.close()


def test_pointing_at_a_choice_marks_it(app):
    from app.wheel_guard import install
    guard = install(app)
    combo = QComboBox(); combo.addItems(["a", "b", "c", "d"]); combo.show(); combo.showPopup(); app.processEvents()
    view = combo.view()
    spot = view.visualRect(view.model().index(2, 0)).center()
    move = QMouseEvent(QEvent.MouseMove, QPointF(spot), QPointF(view.viewport().mapToGlobal(spot)), Qt.NoButton,
                       Qt.NoButton, Qt.NoModifier)
    guard.eventFilter(view.viewport(), move)
    assert view.currentIndex().row() == 2
    combo.hidePopup(); combo.close(); app.removeEventFilter(guard)


def test_notes_that_only_explain_are_not_red():
    from app.roll_finder_dialog import _mix_up
    assert not _mix_up({"odd": "22 against AC 24\nShield +5", "info_only": True})
    assert _mix_up({"odd": "22 against AC 24\nCheck speaker: …", "info_only": False})
    assert not _mix_up({"odd": ""}) and not _mix_up({"odd": "Natural 20"})


def test_a_bad_end_time_is_named_and_cleaned_only_on_yes(app, tmp_path, monkeypatch):
    import json
    from PySide6.QtWidgets import QMessageBox
    from app import transcript_editor as te
    segs = [{"start": float(i), "end": i + 0.5, "text": f"line {i}", "speaker_id": ""} for i in range(3)]
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "metadata_json": "{}", "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.show(); app.processEvents()
    try:
        ed._ensure_row(1)
        ed.table.cellWidget(1, 1).setText("00:00:01.500,")
        with pytest.raises(ValueError, match="row 2: End time"):
            ed._read_rows()
        asked = []
        answer = [QMessageBox.No, QMessageBox.Yes]
        monkeypatch.setattr(te.QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or answer.pop(0))
        ed._timestamp_problem("x")
        assert ed.table.cellWidget(1, 1).text() == "00:00:01.500,"
        ed._timestamp_problem("x")
        assert ed.table.cellWidget(1, 1).text() == "00:00:01.500" and "Line 2, End time" in asked[0]
        assert len(ed._read_rows()) == 3
    finally:
        ed._discard_unsaved = True; ed.reject()
