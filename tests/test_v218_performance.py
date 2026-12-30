"""v2.18: only the new audit events are read. The other speed tests of v2.18 are in test_v21481_tidy (what happens, not how it is written)."""


def test_database_can_fetch_only_audit_events_added_since_cursor(tmp_path):
    from app.database import Database
    import json

    db = Database(str(tmp_path / "audit_cursor.db"))
    campaign_id = db.create_campaign("Witchlight", "D&D", "")
    audio = tmp_path / "session.wav"
    audio.write_bytes(b"audio")
    _, recording_id = db.add_recording(campaign_id, audio)
    run_id = db.save_transcript(recording_id, "en", "large-v3", "before", json.dumps([
        {"_edit_id": "s1", "start": 0, "end": 1, "text": "before", "speaker_id": ""}
    ]))
    cursor = db.transcript_edit_event_cursor(run_id)
    db.update_transcript_run(run_id, "after", json.dumps([
        {"_edit_id": "s1", "start": 0, "end": 1, "text": "after", "speaker_id": ""}
    ]), "{}")
    events = db.transcript_edit_events_since(run_id, cursor)
    assert len(events) == 1
    assert events[0]["event_type"] == "Text corrected"
    db.close()

