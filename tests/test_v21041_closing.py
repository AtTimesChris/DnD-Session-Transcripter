"""v2.104.1: closing the program, or Stop, names the step that is running, not always speaker identification."""
import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox

from test_v266_main_window import app, window   # noqa: F401  (fixtures)


class Worker:
    cancelled = 0
    def cancel(self): self.cancelled += 1


@pytest.mark.parametrize("step, title, words", [
    ("", "Speaker identification is running", "The transcript is not changed"), ("Match voices", "Match voices is running", "The speakers already found are kept."),
    ("Other readings", "Other readings is running", "what was heard so far")])
def test_closing_names_the_step(window, app, monkeypatch, step, title, words):   # noqa: F811
    w, _db, _tmp = window; asked = []; w.diarization_worker = Worker(); w._follow_title = step
    monkeypatch.setattr(QMessageBox, "question", lambda _w, t, text, *a, **k: asked.append((t, text)) or QMessageBox.No)
    e = QCloseEvent(); w.closeEvent(e)
    assert not e.isAccepted() and asked[0][0] == title and words in asked[0][1] and w.diarization_worker.cancelled == 0
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes); w.closeEvent(QCloseEvent())
    assert w.diarization_worker.cancelled == 1 and (step or "speaker identification") in w._diarization_status_text
    w.diarization_worker, w._close_after_diarize = None, False
