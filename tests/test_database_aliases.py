import json
from app.database import Database

def test_only_canonical_spelling_goes_to_whisper(tmp_path):
    # v2.29r2: aliases are often mishearings ("Glean", "Zoo"); they must not prime Whisper.
    db=Database(str(tmp_path/"test.sqlite"))
    campaign_id=db.create_campaign("Test Campaign", "D&D", "")
    db.save_campaign_dictionary(campaign_id,[
        {"canonical_name":"Gleam","aliases":"Glean, Gleem","approved_for_whisper":True},
        {"canonical_name":"Tsu","aliases":"Sue, Zoo","approved_for_whisper":True},
        {"canonical_name":"Red","aliases":"","approved_for_whisper":False}])
    prompt=db.campaign_prompt_context(campaign_id)
    hot=db.campaign_hotwords(campaign_id)
    for text in (prompt, hot):
        assert "Gleam" in text and "Tsu" in text
        for alias in ("Glean", "Gleem", "Sue", "Zoo", "Red"):
            assert alias not in text
    # Aliases are still stored for the editor's correction suggestions.
    row=db.conn.execute("SELECT aliases FROM campaign_dictionary WHERE canonical_name='Gleam'").fetchone()
    assert row["aliases"]=="Glean, Gleem"
    db.close()


def test_hotwords_off_by_default():
    from app.config import default_config
    assert default_config()["whisper_use_hotwords"] is False
    assert default_config()["use_campaign_context"] is False


def test_example_config_matches_defaults():
    import json
    from pathlib import Path
    example=json.loads((Path(__file__).resolve().parent.parent/"config.example.json").read_text(encoding="utf-8"))
    assert example["whisper_use_hotwords"] is False
    assert example["use_campaign_context"] is False


def test_partial_transcript_keeps_partial_job_status(tmp_path):
    audio=tmp_path/"sample.wav"
    audio.write_bytes(b"RIFF")
    db=Database(str(tmp_path/"partial.sqlite"))
    campaign_id=db.create_campaign("Test Campaign", "D&D", "")
    ok,recording_id=db.add_recording(campaign_id,str(audio))
    assert ok
    db.save_transcript(recording_id,"en","large-v3","partial","[]","cuda","float16",
        json.dumps({"completion_status":"PARTIAL_INTERRUPTED","stopped_early":True,
                    "audio_duration_seconds":100,"transcribed_until_seconds":30}))
    assert db.all_jobs()[0]["stage"]=="Partial"
    assert db.get_recording(recording_id)["status"]=="Partially transcribed"
    db.close()


def test_clear_processing_jobs_preserves_running(tmp_path):
    audio=tmp_path/"sample.wav"; audio.write_bytes(b"RIFF")
    db=Database(str(tmp_path/"queue.sqlite"))
    campaign_id=db.create_campaign("Queue Test", "D&D", "")
    ok, recording_id=db.add_recording(campaign_id, str(audio))
    assert ok
    job=db.conn.execute("SELECT id FROM processing_jobs WHERE recording_id=?", (recording_id,)).fetchone()[0]
    db.set_job_stage(job, "Completed")
    removed=db.clear_processing_jobs(("Completed", "Partial", "Failed", "Queued"))
    assert removed == 1
    assert db.all_jobs() == []
    db.close()
