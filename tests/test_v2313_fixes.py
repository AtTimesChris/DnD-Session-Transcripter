import json

from app.range_merge import build_slots_multi, split_segment, apply_choices, NEW


def seg(i, a, b, text, sid="SPEAKER_00", reviewed=False):
    return {"_edit_id": i, "start": a, "end": b, "text": text, "speaker_id": sid, "speaker_confirmed": reviewed,
            "confirmed_voice_sample": False, "words": []}


WORDS = [{"start": 10.0, "end": 10.4, "word": " Yes."}, {"start": 10.9, "end": 11.1, "word": " Oh,"},
         {"start": 11.1, "end": 11.4, "word": " it's"}, {"start": 11.4, "end": 11.6, "word": " me"}]
LINE = {"start": 10.0, "end": 11.6, "text": "Yes. Oh, it's me", "words": WORDS}


def test_split_uses_word_timings():
    first, second = split_segment(LINE, 4)
    assert (first["text"], first["start"], first["end"]) == ("Yes.", 10.0, 10.9)
    assert (second["text"], second["start"], second["end"]) == ("Oh, it's me", 10.9, 11.6)
    assert [w["word"] for w in first["words"]] == [" Yes."] and len(second["words"]) == 3


def test_split_without_words_uses_share_of_text_and_refuses_empty_side():
    a, b = split_segment({"start": 0.0, "end": 10.0, "text": "aaaaa bbbbb", "words": []}, 5)
    assert a["text"] == "aaaaa" and b["text"] == "bbbbb" and 4.0 < a["end"] == b["start"] < 5.0
    assert split_segment(LINE, 0) is None and split_segment(LINE, len(LINE["text"])) is None


def test_split_line_gets_two_speakers():
    current = [seg("a", 0, 5, "before"), seg("d", 30, 32, "after", "SPEAKER_02")]
    slots = build_slots_multi(current, [(9.0, 12.0, [LINE])])
    assert len(slots) == 1
    slots[0]["new"][0:1] = list(split_segment(LINE, 4))   # what the merge window's Split does
    ids = iter(["n1", "n2"])
    merged, summary = apply_choices(current, slots, [NEW], speakers=[["SPEAKER_05", "SPEAKER_06"]], new_id=lambda: next(ids))
    by_id = {s["_edit_id"]: s["speaker_id"] for s in merged}
    assert by_id == {"a": "SPEAKER_00", "n1": "SPEAKER_05", "n2": "SPEAKER_06", "d": "SPEAKER_02"}
    assert summary["speakers_from"] == "your choice" and summary["picked_ids"] == ["n1", "n2"]


def test_several_ranges_make_one_list_of_rows():
    current = [seg("a", 0, 5, "first"), seg("b", 50, 52, "second")]
    ranges = [(48.0, 55.0, [{"start": 50.0, "end": 52.0, "text": "second again"}]),
              (6.0, 9.0, [{"start": 6.5, "end": 8.0, "text": "a hole filled"}])]
    slots = build_slots_multi(current, ranges)
    assert [s["range"] for s in slots] == [(6.0, 9.0), (48.0, 55.0)]
    assert [len(s["current"]) for s in slots] == [0, 1]


def test_delete_recording_removes_everything_after_export(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "D&D", "")
    audio = tmp_path / "a.m4a"; audio.write_bytes(b"x" * 10)
    other = tmp_path / "b.m4a"; other.write_bytes(b"y" * 10)
    rid = db.add_recording(cid, str(audio))[1]; keep = db.add_recording(cid, str(other))[1]
    run = db.save_transcript(rid, "en", "large-v3", "hi", json.dumps([{"start": 0, "end": 1, "text": "hi"}]))
    db.save_transcript(keep, "en", "large-v3", "keep", json.dumps([{"start": 0, "end": 1, "text": "keep"}]))
    db.save_diarization_turns(run, [{"start": 0, "end": 1, "speaker_id": "S"}])
    db.add_name_review_run_skips(run, [("Corin", "Iris")])
    db.add_processing_task(rid, "transcribe")
    data = db.export_recording(rid)
    assert data["recording"]["id"] == rid and data["transcript_runs"][0]["diarization_turns"]
    assert db.delete_recording(rid) == 1
    assert db.get_recording(rid) is None and db.transcript_runs(rid) == [] and db.diarization_turns(run) == []
    assert db.name_review_run_skips(run) == []
    assert db.conn.execute("SELECT COUNT(*) FROM processing_tasks WHERE recording_id=?", (rid,)).fetchone()[0] == 0
    assert db.get_recording(keep) is not None and len(db.transcript_runs(keep)) == 1
    assert audio.exists()   # the audio file itself is never deleted
    db.close()
