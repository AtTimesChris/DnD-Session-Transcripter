"""v2.148.2: pausing and stopping a transcription, on the real loop with a made-up Whisper, and with the buttons you see. Three hidden buttons from before the
queue are gone; one of them held whether a transcription was paused."""
import json
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox

from app import transcription as tr
from tests.test_v2122_phone import app, window   # noqa: F401


class Run:
    """A transcription of five lines in a thread; Whisper gives a line each time give() is called."""
    def __init__(self, monkeypatch, tmp_path):
        import faster_whisper
        self.more, self.asked, self.done, self.failed = threading.Semaphore(0), 0, [], []
        def lines():
            for n in range(5):
                self.asked = n + 1; assert self.more.acquire(timeout=20)
                yield SimpleNamespace(start=n * 2.0, end=n * 2.0 + 1, text=f"line {n}", words=[])
        monkeypatch.setattr(faster_whisper, "WhisperModel", lambda *a, **k: SimpleNamespace(transcribe=lambda *a, **k: (lines(), SimpleNamespace(language="en"))))
        monkeypatch.setattr(tr, "normalise_audio", lambda path, *a, **k: path); monkeypatch.setattr(tr, "register_nvidia_dll_dirs", lambda: None)
        self.worker = tr.TranscriptionWorker("rec", str(tmp_path / "x.wav"), output_root=str(tmp_path))
        self.worker.finished.connect(lambda *a: self.done.append(a[-1]), Qt.DirectConnection); self.worker.failed.connect(lambda *a: self.failed.append(a), Qt.DirectConnection)
        self.thread = threading.Thread(target=self.worker.run, daemon=True); self.thread.start(); self.until(1)

    def until(self, n):
        """Whisper is asked for line n: the lines before it are written."""
        end = time.time() + 20
        while self.asked < n and time.time() < end: time.sleep(0.01)
        assert self.asked >= n and not self.failed, self.failed

    def give(self, n=1):
        for _ in range(n): self.more.release()

    def result(self):
        self.thread.join(20); assert not self.thread.is_alive() and not self.failed, self.failed
        text, about = self.done[0].split("\n__METADATA__\n"); return len(json.loads(text)["segments"]), json.loads(about)["completion_status"]

    def end(self):
        self.worker.stop(); self.give(9); self.thread.join(20)


@pytest.fixture
def run(app, monkeypatch, tmp_path):   # noqa: F811
    r = Run(monkeypatch, tmp_path); yield r; r.end()


@pytest.fixture
def main(window, run, monkeypatch):   # noqa: F811
    """The main window with this transcription running and the queue stopped."""
    w = window[0]; w.asked, w.answer, w.told = [], QMessageBox.Yes, []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: w.asked.append(a[1]) or w.answer); monkeypatch.setattr(w, "_notify", lambda text, *a, **k: w.told.append(text))
    w._queue_running = w._queue_paused = False; w.transcription_worker = run.worker; w._close_after_stop = False
    yield w
    w.transcription_worker = None; w._queue_running = w._queue_paused = False; w._close_after_stop = False; w.pause_queue_btn.setText("Pause queue")


def test_paused_it_waits_and_goes_on_with_nothing_lost(run):
    run.give(); run.until(2); run.worker.pause(); assert run.worker.paused
    run.give(4); time.sleep(0.4); assert run.asked == 2 and run.thread.is_alive()
    run.worker.resume(); assert not run.worker.paused and run.result() == (5, "COMPLETE")


def test_stopped_while_paused_it_saves_what_is_done(run):
    run.give(); run.until(2); run.worker.pause(); run.give(4); time.sleep(0.1); run.worker.stop()
    assert run.result() == (2, "PARTIAL_STOPPED")


def test_pause_after_stop_does_not_hold_it_for_ever(run):
    run.give(); run.until(2); run.worker.stop(); run.worker.pause(); assert not run.worker.paused
    run.give(4); assert run.result() == (2, "PARTIAL_STOPPED")


def test_the_pause_button_pauses_and_goes_on(main, run):
    main.pause_queue_btn.click(); assert run.worker.paused and "Paused" in main.progress_label.text()
    main.pause_queue_btn.click(); assert not run.worker.paused and not main._queue_paused


def test_with_the_queue_running_pause_is_the_queues(main, run):
    main._queue_running, main._queue_active_task_id = True, "t"
    try:
        main.pause_queue_btn.click(); assert main._queue_paused and not run.worker.paused and main.pause_queue_btn.text() == "Resume queue"
        main.pause_queue_btn.click(); assert not main._queue_paused
    finally:
        main._queue_active_task_id = None


def test_stop_now_asks_and_then_pause_only_tells(main, run):
    main.answer = QMessageBox.No; main.stop_now_btn.click(); assert main.asked == ["Stop transcription"] and not run.worker.stopping
    main.answer = QMessageBox.Yes; main.stop_now_btn.click(); assert run.worker.stopping
    main.pause_queue_btn.click(); assert not run.worker.paused and "stopping" in main.told[-1]
    run.give(5); assert run.result() == (1, "PARTIAL_STOPPED")


def test_closing_the_program_stops_and_saves_first(main, run):
    e = QCloseEvent(); main.answer = QMessageBox.No; main.closeEvent(e); assert not e.isAccepted() and not run.worker.stopping
    e = QCloseEvent(); main.answer = QMessageBox.Yes; main.closeEvent(e); assert not e.isAccepted() and run.worker.stopping


def test_nothing_running_is_told_and_the_end_clears_it(main):
    main.on_transcription_thread_finished(); assert main.transcription_worker is None
    main.pause_queue_btn.click(); main.stop_now_btn.click(); assert main.told == ["Nothing is running to pause.", "Nothing is running."]
