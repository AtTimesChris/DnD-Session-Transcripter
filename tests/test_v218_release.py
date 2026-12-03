import json
from app.config import APP_VERSION
from app.database import Database


def test_version_strings_match_app_version():
    # Launcher and installer banners must show the same version as the app.
    from pathlib import Path
    root=Path(__file__).resolve().parent.parent
    for name in ("RUN.bat", "INSTALL.bat", "INSTALL_DIARIZATION.bat", "README.md"):
        assert f"v{APP_VERSION}" in (root/name).read_text(encoding="utf-8", errors="replace"), name


def test_separate_database_connection_can_persist_editor_snapshot(tmp_path):
    db_path = tmp_path / "sessionkeeper.sqlite3"
    primary = Database(str(db_path))
    campaign_id = primary.create_campaign("Witchlight", "D&D", "")
    audio = tmp_path / "session.wav"
    audio.write_bytes(b"audio")
    ok, recording_id = primary.add_recording(campaign_id, audio)
    assert ok
    run_id = primary.save_transcript(recording_id, "en", "large-v3", "before", json.dumps([
        {"_edit_id": "segment-1", "start": 0.0, "end": 1.0, "text": "before", "speaker_id": ""}
    ]))

    # The editor autosave worker uses its own Database/SQLite connection.
    worker_db = Database(str(db_path))
    worker_db.update_transcript_run(run_id, "after", json.dumps([
        {"_edit_id": "segment-1", "start": 0.0, "end": 1.0, "text": "after", "speaker_id": ""}
    ]), "{}")
    worker_db.close()

    saved = primary.conn.execute("SELECT text_content FROM transcript_runs WHERE id=?", (run_id,)).fetchone()
    assert saved["text_content"] == "after"
    events = primary.transcript_edit_events(run_id)
    assert any(event["event_type"] == "Text corrected" for event in events)
    primary.close()


def test_stopped_transcription_metadata_is_preserved(tmp_path):
    db = Database(str(tmp_path / "partial.db"))
    campaign_id = db.create_campaign("Witchlight", "D&D", "")
    audio = tmp_path / "partial.wav"
    audio.write_bytes(b"audio")
    ok, recording_id = db.add_recording(campaign_id, audio)
    assert ok
    metadata = {"stopped_early": True, "completion_status": "PARTIAL_STOPPED", "transcribed_until_seconds": 12.0}
    run_id = db.save_transcript(recording_id, "en", "large-v3", "partial", "[]", "cuda", "int8_float16", json.dumps(metadata))
    run = db.conn.execute("SELECT metadata_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()
    parsed = json.loads(run["metadata_json"])
    assert parsed["stopped_early"] is True
    assert db.get_recording(recording_id)["status"] == "Partially transcribed"
    db.close()
