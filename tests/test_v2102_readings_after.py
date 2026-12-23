"""v2.102: Prepare other readings as the last step after Identify speakers, only when the setting is on (made-up lines; Whisper is a small function)."""
import pytest
from PySide6.QtWidgets import QMessageBox

from app import campaign_settings
from app import other_readings as o
from app.readings_panel import kept_for
from test_v266_main_window import app, window   # noqa: F401  (fixtures)
from test_v295_prepare_readings import heard, session, wait   # noqa: F401  (fixture)


@pytest.fixture
def ready(window, monkeypatch):   # noqa: F811
    w, db, tmp = window; monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("asked a question"))
    w.config.update(whisper_device="cuda", readings_after_identify=True, match_voices_after_identify=False, missed_speech_after_identify=False)
    w._diarization_last_error = w._diarization_cancelled = False
    return w, db, session(w, db, tmp, "one")


def finish_identify(w, app, run_id):   # noqa: F811
    w._voice_follow = (run_id, ("_match_voices_after", "_missed_after", "_second_voices_after", "_readings_after"))
    w.on_diarization_thread_finished(); wait(w, app)


def test_it_is_the_last_step_and_changes_no_line(ready, app, heard):   # noqa: F811
    w, db, (rec, run_id) = ready; text = lambda: db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0]
    before = text(); finish_identify(w, app, run_id)
    assert len(kept_for(db, run_id)) == 30 and text() == before and w._voice_follow is None and w._readings_run is None
    n = len(heard); finish_identify(w, app, run_id); assert len(heard) == n   # nothing left to listen to


@pytest.mark.parametrize("why", ["off", "unset", "cpu", "no file", "failed", "campaign"])
def test_not_when(ready, app, heard, why):   # noqa: F811
    w, db, (rec, run_id) = ready
    if why == "off": w.config["readings_after_identify"] = False
    if why == "unset": w.config.pop("readings_after_identify")
    if why == "cpu": w.config["whisper_device"] = "cpu"
    if why == "no file": db.conn.execute("UPDATE recordings SET original_path='Z:/not/here.wav'"); db.conn.commit()
    if why == "failed": w._diarization_last_error = True
    if why == "campaign": campaign_settings.save_settings({}, db, w.current_campaign_id, {"readings_after_identify": False}, True)
    finish_identify(w, app, run_id); assert heard == [] and kept_for(db, run_id) == {}


def test_a_fault_in_whisper_leaves_the_queue_going(ready, app, heard, monkeypatch):   # noqa: F811
    w, db, (rec, run_id) = ready; done = []
    monkeypatch.setattr(o, "listen", lambda *a, **k: 1 / 0); monkeypatch.setattr(w, "_finish_queued_task", lambda bad, why: done.append((bool(bad), why))); w._queue_active_task_id = "t"
    finish_identify(w, app, run_id); w._queue_active_task_id = None
    assert done == [(False, "")] and kept_for(db, run_id) == {}   # Identify speakers itself went well


def test_the_setting_is_in_audio_settings(app):   # noqa: F811
    from app.audio_settings import AudioSettingsDialog
    d = AudioSettingsDialog({}); assert d.values()["readings_after_identify"] is False
    d = AudioSettingsDialog({"readings_after_identify": True}); assert d.values()["readings_after_identify"] is True and "readings_after_identify" in campaign_settings.KEYS
