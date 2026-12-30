"""v2.57.1: time left for speaker identification, from pyannote's batch progress and the last run's speed."""
import copy
import json
import logging

import pytest
from PySide6.QtWidgets import QApplication

from app.diarization_progress import DiarizationProgress, clock, load_rates, save_rates


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_clock_format():
    assert clock(65) == "1:05"
    assert clock(3725) == "1:02:05"
    assert clock(-3) == "0:00"


def test_first_run_shows_time_left_in_the_step_only():
    c = Clock()
    p = DiarizationProgress(3600, rates={}, now=c)
    msg, pct = p.update("segmentation", 0, 100)
    assert "step 1 of 2" in msg and "calculating estimate" in msg and pct == 0
    c.t += 10
    msg, pct = p.update("segmentation", 25, 100)          # 10 s for 25 batches: 30 s more
    assert "about 0:30 left in this step" in msg and pct == 25
    assert p.update("segmentation", None, None) is None   # the hook's call with no progress
    assert p.update("discrete_diarization", 1, 1) is None


def test_whole_run_estimate_from_the_last_runs_speed():
    c = Clock()
    rates = {"segmentation": 40.0, "embeddings": 300.0, "rest": 60.0}   # seconds per hour of audio
    p = DiarizationProgress(7200, rates=rates, now=c)     # two hours: embeddings 600 s, rest 120 s
    p.update("segmentation", 0, 100)
    c.t += 20
    msg, pct = p.update("segmentation", 50, 100)          # 20 s left here, then 600 + 120
    assert "about 12:20 remaining" in msg
    assert 0 < pct < 5
    c.t += 20
    p.update("segmentation", 100, 100)
    p.update("embeddings", 0, 200)
    c.t += 100
    msg, pct = p.update("embeddings", 50, 200)            # 300 s left here, then 120
    assert "step 2 of 2" in msg and "about 7:00 remaining" in msg
    assert p.rest_message().endswith("about 2:00 remaining")


def test_rates_are_measured_saved_and_read_back(tmp_path):
    c = Clock()
    p = DiarizationProgress(1800, now=c)                  # half an hour of audio
    p.update("segmentation", 0, 10); c.t += 30; p.update("segmentation", 10, 10)
    p.update("embeddings", 0, 10); c.t += 120; p.update("embeddings", 10, 10)
    c.t += 15
    rates = p.rates_for(c.t)
    assert rates == {"segmentation": 60.0, "embeddings": 240.0, "rest": 30.0}
    path = tmp_path / "diarization_timing.json"
    save_rates(path, "cuda", rates)
    save_rates(path, "cpu", {"segmentation": 500.0})
    assert load_rates(path, "cuda") == rates             # the other device's entry is kept apart
    assert load_rates(path, "cpu") == {"segmentation": 500.0}
    assert load_rates(tmp_path / "missing.json", "cuda") == {}
    (tmp_path / "bad.json").write_text("not json", encoding="utf-8")
    assert load_rates(tmp_path / "bad.json", "cuda") == {}


def test_worker_hook_sends_time_left_and_still_stops(app):
    from app.diarization import DiarizationWorker, _Cancelled
    worker = DiarizationWorker("run", "rec", "nowhere.wav", "[]", "token")
    c = Clock()
    worker._tracker = DiarizationProgress(3600, now=c)
    seen = []
    worker.progress_detail.connect(lambda m, p: seen.append((m, p)))
    worker._hook("segmentation", None, file={}, total=10, completed=0)
    c.t += 5
    worker._hook("segmentation", None, file={}, total=10, completed=10)   # the last batch is always sent
    worker._hook("embeddings", None, file={}, total=4, completed=4)
    assert any("left in this step" in m or "calculating" in m for m, _ in seen)
    assert "grouping voices" in seen[-1][0]
    worker.cancel()
    with pytest.raises(_Cancelled):
        worker._hook("embeddings", None, file={}, total=4, completed=1)


def test_progress_window_fills_and_shows_time_left(app, tmp_path):
    from app import theme
    from app.config import load_config
    from app.database import Database
    from app.diarization import DiarizationWorker
    from app.main_window import MainWindow
    cfg = copy.deepcopy(load_config()); theme.configure(cfg)
    db = Database(str(tmp_path / "probe.sqlite3")); db.create_campaign("Probe")
    w = MainWindow(db, cfg, logging.getLogger("probe"))
    try:
        from app.background import WorkBar
        w.diarization_progress = WorkBar("Identifying speakers", w, "Starting speaker identification…")
        worker = DiarizationWorker("run", "rec", "nowhere.wav", "[]", "token")
        worker.progress_detail.connect(w.on_diarization_progress_detail)
        worker.progress_detail.emit("Identifying speakers · step 1 of 2, finding when people speak · about 3:00 remaining", 42.0)
        assert w.diarization_progress.maximum() == 100 and w.diarization_progress.value() == 42
        assert "about 3:00 remaining" in w.diarization_progress.labelText()
        worker.progress_detail.emit("done", 100.0)        # never 100: that would close the window by itself
        assert w.diarization_progress.value() == 99 and w.diarization_progress.isVisible() in (True, False)
    finally:
        w._close_diarization_progress()
        w.close(); db.conn.close()
