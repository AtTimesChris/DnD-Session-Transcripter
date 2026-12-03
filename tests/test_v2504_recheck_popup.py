"""v2.50.4: the speaker re-check counts pop up after the toolbar button too (it runs through the queue)."""
import json
from unittest.mock import MagicMock


def test_a_queued_recheck_shows_its_counts(monkeypatch):
    from app.main_window import MainWindow
    window = MagicMock()
    window._queue_active_task_id = "task"
    window.db.conn.execute.return_value.fetchone.return_value = {"speaker_map_json": "{}", "metadata_json": "{}",
                                                                "recording_id": "r"}
    window.db.get_recording.return_value = {"filename": "Session.m4a", "campaign_id": "c"}
    result = {"segments": [{"text": "hi", "speaker_id": "A"}], "speaker_ids": ["A"],
              "report": {"changed": 3, "reviewed_segments": 1}}
    import app.main_window as mw
    monkeypatch.setattr(mw, "summarise_report", lambda report, speakers: "3 changed")
    MainWindow.on_diarization_finished(window, "run", json.dumps(result), "cpu")
    assert not window.logger.exception.called, window._diarization_status_text
    name, text = window._show_recheck_result.call_args.args
    assert name == "Session.m4a" and "Detected 1 speakers" in text and "3 changed" in text
