import json
from app.ddb_import import extract_public_character_details, clean_public_name_from_html
from app.database import Database


def test_ddb_class_based_character_summary():
    html = (
        '<h1 class="styles_characterName__2x8wQ">Wobbin Burrowfoot</h1>'
        '<div class="ddbc-character-summary">'
        '<span class="ddbc-character-summary__gender">Male</span>'
        '<span class="ddbc-character-summary__race">Halfling</span>'
        '<span class="ddbc-character-summary__classes">Rogue 3</span>'
        '</div>'
    )
    assert clean_public_name_from_html(html) == "Wobbin Burrowfoot"
    assert extract_public_character_details(html) == {
        "name": "Wobbin Burrowfoot", "gender": "Male", "race": "Halfling", "classes": "Rogue 3"
    }


def test_delete_transcript_version_keeps_latest_and_updates_legacy_current(tmp_path):
    db = Database(str(tmp_path / "test.db"))
    cid = db.create_campaign("Test", "D&D", "")
    # Database API requires a real recording row.
    from pathlib import Path
    audio = tmp_path / "audio.wav"; audio.write_bytes(b"test")
    ok, rid = db.add_recording(cid, audio)
    assert ok
    first = db.save_transcript(rid, "en", "large-v3", "first", json.dumps([]))
    second = db.save_transcript(rid, "en", "large-v3", "second", json.dumps([]))
    assert db.delete_transcript_run(first) is True
    assert db.conn.execute("SELECT COUNT(*) FROM transcript_runs WHERE recording_id=?", (rid,)).fetchone()[0] == 1
    assert db.get_transcript(rid)["text_content"] == "second"
    try:
        db.delete_transcript_run(second)
    except ValueError as exc:
        assert "last transcript" in str(exc).lower()
    else:
        raise AssertionError("Deleting the last transcript should be blocked")
    db.close()
