import json
from app.database import Database


def test_processing_task_queue_order_and_clear(tmp_path):
    db = Database(str(tmp_path / "queue.db"))
    campaign = db.create_campaign("Witchlight", "D&D", "")
    audio = tmp_path / "session04.wav"
    audio.write_bytes(b"audio")
    ok, recording_id = db.add_recording(campaign, audio)
    assert ok
    first = db.add_processing_task(recording_id, "transcribe")
    second = db.add_processing_task(recording_id, "diarize")
    assert db.next_processing_task()["id"] == first
    db.update_processing_task(first, "Running")
    db.update_processing_task(first, "Completed")
    assert db.next_processing_task()["id"] == second
    db.update_processing_task(second, "Failed", "test failure")
    assert db.clear_pending_processing_tasks() == 1
    assert db.queued_processing_tasks(True)[0]["stage"] == "Completed"
    assert db.clear_processing_task_history() == 1
    assert db.queued_processing_tasks(True) == []
    db.close()


def test_task_queue_rejects_unknown_task_type(tmp_path):
    db = Database(str(tmp_path / "queue.db"))
    campaign = db.create_campaign("Test", "D&D", "")
    audio = tmp_path / "session.wav"; audio.write_bytes(b"audio")
    _, recording_id = db.add_recording(campaign, audio)
    try:
        db.add_processing_task(recording_id, "magic")
    except ValueError:
        pass
    else:
        raise AssertionError("Unknown task types must be rejected")
    db.close()


def test_witchlight_session04_mishearings_are_candidates_not_auto_replacements(tmp_path, monkeypatch):
    import json
    from app import database
    local = tmp_path / "candidates.json"   # made-up rows (the real file lives in data/, never uploaded)
    local.write_text(json.dumps([["Tor Vac", "Torvak", "04"], ["Mira Cloddson", "Mira Clopson", "04"]]), encoding="utf-8")
    monkeypatch.setattr(database, "CANDIDATES_FILE", local)
    db = Database(str(tmp_path / "witchlight.db"))
    campaign = db.create_campaign("Wild Beyond the Witchlight", "D&D", "")
    entries = db.campaign_mishearings(campaign)
    mapping = {row["heard_text"]: row["intended_text"] for row in entries}
    assert mapping["Tor Vac"] == "Torvak"
    assert mapping["Mira Cloddson"] == "Mira Clopson"
    assert all(row["status"] == "Candidate" for row in entries)
    db.close()


def test_running_task_is_requeued_after_restart(tmp_path):
    path = tmp_path / "restart.db"
    db = Database(str(path))
    campaign = db.create_campaign("Test", "D&D", "")
    audio = tmp_path / "restart.wav"; audio.write_bytes(b"audio")
    _, recording_id = db.add_recording(campaign, audio)
    task_id = db.add_processing_task(recording_id, "transcribe")
    db.update_processing_task(task_id, "Running")
    db.close()
    db = Database(str(path))
    task = db.conn.execute("SELECT * FROM processing_tasks WHERE id=?", (task_id,)).fetchone()
    assert task["stage"] == "Queued"
    assert "restart" in task["last_error"].lower()
    db.close()
