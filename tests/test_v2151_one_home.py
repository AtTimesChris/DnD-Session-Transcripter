"""v2.151: rules that stood in several places have one home; what they do is tested here."""
import json

import pytest


# ---- T1: is this the same word -------------------------------------------------------------------------------------
def test_a_curly_apostrophe_is_not_another_word():
    from app.alternatives_dialog import changed_words
    assert changed_words("we don't know", [{"text": "we don\u2019t know"}]) == {0: set()}
    assert changed_words("we don\u2019t know", [{"text": "we don't know"}]) == {0: set()}


def test_a_letter_with_an_accent_is_a_letter():
    from app.alternatives_dialog import changed_words
    assert changed_words("Tha speaks", [{"text": "Th\u00e9a speaks"}]) == {0: {0}}
    assert changed_words("Th\u00e9a speaks", [{"text": "Th\u00e9a, speaks!"}]) == {0: set()}


@pytest.mark.parametrize("written,heard", [("I don\u2019t know", "don't"), ("I don't know", "don\u2019t"), ("I don\u2019t know", "don\u2019t")])
def test_a_doubtful_word_is_found_with_either_apostrophe(written, heard):
    from app.doubt import doubtful_words
    seg = {"text": written, "words": [{"word": " I", "probability": 0.9}, {"word": " " + heard, "probability": 0.2}, {"word": " know", "probability": 0.9}]}
    assert doubtful_words(seg) == [(2, 7, written[2:7], 0.2)]


# ---- T2: whose row is this -----------------------------------------------------------------------------------------
def test_whose_row():
    from app.whose import by, whose
    roll = {"kind": "damage", "character": "", "player": "Robin", "target": "Ogre"}
    assert (by(roll), whose(roll)) == ("Robin", "Robin")
    assert whose({"kind": "taken", "target": "Mira", "character": "Ogre"}) == "Mira"
    assert whose({"type": "taken", "target": None}) == "" == whose({"kind": "attack"}) == by({})   # a row of the roll finder has a type
    assert whose({"type": "roll", "kind": "damage", "character": "Mira", "player": "Robin", "target": "Ogre"}) == "Mira"


def test_which_character_a_speaker_plays():
    """Player Assignment goes before what an older transcript says, in the rolls, What happened and the session note alike."""
    from app.people import plays
    from app.session_note import character_of
    entry = {"player": "Robin", "character": "Old Name", "role": "Player"}
    assert plays(entry, {"robin": "Mira"}) == "Mira" and plays(entry, {}) == "Old Name" and plays({"player": "Robin"}, None) == ""
    who = character_of({"S1": entry, "S2": {"player": "Kit"}, "S3": {"player": "Sam", "role": "DM"}}, {"Robin": "Mira"})
    assert [who(s) for s in ("S1", "S2", "S3", "S9")] == ["Mira", "Kit", "", ""]


# ---- T3: what the DM says after a roll -----------------------------------------------------------------------------
def test_what_the_dm_says_after_a_roll_and_after_an_attack():
    from app.context_clues import attack_result_lines
    from app.roll_finder import result_lines
    line = lambda t, text, who="D": {"start": t, "end": t + 1.0, "speaker_id": who, "text": text}
    said = [line(11, "Does that hit?"), line(13, "That hits him."), line(14.5, "He looks hurt."), line(25, "Later on.")]
    assert attack_result_lines(said, {"D"}, 10) == ("hit", said[1:3])
    # with a number in it the line can still say that an attack hit, but it is no answer to a check
    number = [line(11, "17 hits."), line(12, "You find a small door behind it.")]
    assert attack_result_lines(number, {"D"}, 10)[0] == "hit"
    assert result_lines([line(11, "I rolled 17, you failed."), number[1]], {"D"}, 10) == ("pass", [number[1]])
    assert attack_result_lines([line(11, "Okay then, next.")], {"D"}, 10)[1] and not result_lines([line(11, "Okay then, next.")], {"D"}, 10)[1]
    assert result_lines(said, (), 10) == (None, []) and attack_result_lines(said, (), 10) == ("", [])


# ---- T4: may Whisper start -----------------------------------------------------------------------------------------
def test_missing_cuda_files_always_come_with_what_to_do(monkeypatch):
    from app import other_readings, runtime
    monkeypatch.setattr(runtime, "cuda_runtime_status", lambda: {"cublas64_12.dll": False, "cudnn64_9.dll": True})
    with pytest.raises(RuntimeError) as told:
        runtime.need_cuda()
    assert "cublas64_12.dll" in str(told.value) and "cudnn64_9.dll" not in str(told.value) and "INSTALL.bat" in str(told.value)
    worker = other_readings.Reader.__new__(other_readings.Reader)
    worker.args = ("r", "a.wav", "x", "large-v3", "cuda", "float16")
    with pytest.raises(RuntimeError, match="INSTALL.bat"):
        worker._whisper()


# ---- T5, T6: the database is asked in one place, and there is one queue --------------------------------------------
@pytest.fixture
def db(tmp_path):
    from app.database import Database
    d = Database(str(tmp_path / "t.sqlite3"))
    yield d
    d.close()


def _recording(db, tmp_path, name="one.wav"):
    p = tmp_path / name; p.write_bytes(b"RIFF")
    c = db.create_campaign("Test")
    return c, db.add_recording(c, str(p))[1]


def test_one_version_and_whose_it_is(db, tmp_path):
    c, rid = _recording(db, tmp_path)
    run = db.save_transcript(rid, "en", "m", "", json.dumps([{"start": 0, "end": 1, "text": "Hi"}]))
    assert db.run(run)["recording_id"] == rid
    assert dict(db.run_owner(run)) == {"recording_id": rid, "campaign_id": c, "filename": "one.wav"}
    assert db.run("gone") is None and db.run_owner("gone") is None
    assert [r["id"] for r in db.all_runs()] == [run]


def test_a_new_recording_is_not_shown_as_queued(db, tmp_path):
    """The old queue gave every imported recording a line "Queued", though nothing was going to be done with it."""
    c, rid = _recording(db, tmp_path)
    assert db.conn.execute("SELECT COUNT(*) FROM processing_jobs").fetchone()[0] == 0
    assert db.queued_processing_tasks(True) == []


def test_the_sessions_list_still_says_why_a_transcription_failed(db, tmp_path):
    c, rid = _recording(db, tmp_path)
    says = lambda: db.recordings(c)[0]["last_error"] or ""
    assert says() == ""
    one = db.add_processing_task(rid, "transcribe"); db.update_processing_task(one, "Failed", "no room on the disk")
    after = db.add_processing_task(rid, "diarize"); db.update_processing_task(after, "Failed", "Not run")
    assert says() == "no room on the disk"          # the cause, not the step that was skipped for it
    two = db.add_processing_task(rid, "transcribe"); db.update_processing_task(two, "Running")
    assert says() == ""
    db.update_processing_task(two, "Completed"); assert says() == ""


def test_old_queue_rows_stay_where_they_are(tmp_path):
    from app.database import Database
    path = str(tmp_path / "old.sqlite3")
    d = Database(path); c, rid = _recording(d, tmp_path)
    with d.conn:
        d.conn.execute("INSERT INTO processing_jobs(id,recording_id,stage,progress,created_at,updated_at) VALUES('j',?,'Queued',0,'a','a')", (rid,))
    d.close(); d = Database(path)
    d.save_transcript(rid, "en", "m", "", "[]"); d.clear_processing_task_history(); d.clear_pending_processing_tasks()
    assert tuple(d.conn.execute("SELECT id, stage FROM processing_jobs").fetchone()) == ("j", "Queued")
    d.close()
