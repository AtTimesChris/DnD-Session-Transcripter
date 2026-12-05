import json
import wave

from app.range_merge import build_slots, apply_choices, can_use_new, selection_range, KEEP, NEW
from app.range_transcribe import shift_segments, whisper_options, read_clip


def seg(i, a, b, text, sid="SPEAKER_00", reviewed=False):
    return {"_edit_id": i, "start": a, "end": b, "text": text, "speaker_id": sid, "speaker_confirmed": reviewed,
            "confirmed_voice_sample": False, "words": []}


CURRENT = [seg("a", 0, 5, "before the range"),
           seg("b", 10, 12, "Gleam gleam gleam", "SPEAKER_01"),
           seg("c", 13, 15, "kept by review", "SPEAKER_02", reviewed=True),
           seg("d", 30, 32, "after the range")]
NEW_SEGS = [{"start": 8.0, "end": 9.5, "text": "from the padding"},           # middle before the range: ignored
            {"start": 10.0, "end": 12.0, "text": "Guiding Bolt on the gleam", "words": [{"start": 10.0, "end": 10.5, "word": " Guiding"}]},
            {"start": 13.2, "end": 14.8, "text": "a different version"},      # overlaps the reviewed segment: locked
            {"start": 18.0, "end": 21.0, "text": "speech the first run lost"}]  # a hole


def test_slots_line_up_and_lock_reviewed():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    assert [(len(s["current"]), len(s["new"]), s["locked"]) for s in slots] == [(1, 1, False), (1, 1, True), (0, 1, False)]
    assert [can_use_new(s) for s in slots] == [True, False, True]


def test_nothing_changes_unless_new_is_picked():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    merged, summary = apply_choices(CURRENT, slots, [KEEP] * len(slots))
    assert merged == sorted(CURRENT, key=lambda s: s["start"]) and summary["added"] == 0


def test_use_new_replaces_unreviewed_and_fills_holes_but_never_reviewed():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    ids = iter(["n1", "n2", "n3"])
    merged, summary = apply_choices(CURRENT, slots, [NEW, NEW, NEW], new_id=lambda: next(ids))
    texts = [s["text"] for s in merged]
    assert texts == ["before the range", "Guiding Bolt on the gleam", "kept by review", "speech the first run lost", "after the range"]
    assert summary == {"rows_used": 2, "removed": 1, "reviewed_removed": 0, "added": 2, "words_before": 3, "words_after": 10,
                       "speakers_from": "replaced segments (please check)", "new_ids": ["n1", "n2"], "picked_ids": []}
    new = [s for s in merged if s["_edit_id"] in ("n1", "n2")]
    assert all(not s["speaker_confirmed"] for s in new)
    assert new[0]["speaker_id"] == "SPEAKER_01"   # from the segment it replaced
    assert new[0]["words"][0]["word"] == " Guiding"
    assert new[1]["speaker_id"] == "SPEAKER_02"   # hole: nearest current segment


def test_speakers_from_saved_turns_when_available():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    turns = [{"start": 9.0, "end": 12.5, "speaker_id": "SPEAKER_03"}, {"start": 17.5, "end": 22.0, "speaker_id": "SPEAKER_04"}]
    merged, summary = apply_choices(CURRENT, slots, [NEW, KEEP, NEW], turns=turns, new_id=iter(["x", "y"]).__next__)
    by_id = {s["_edit_id"]: s["speaker_id"] for s in merged}
    assert by_id["x"] == "SPEAKER_03" and by_id["y"] == "SPEAKER_04" and summary["speakers_from"] == "speaker turns"


def test_selection_range_and_shift():
    assert selection_range([CURRENT[1], CURRENT[2]], padding=1) == (9, 16)
    shifted = shift_segments([{"start": 0.5, "end": 1.0, "text": " hi ", "words": [{"start": 0.5, "end": 1.0, "word": " hi"}]}], 100.0)
    assert shifted == [{"start": 100.5, "end": 101.0, "text": "hi", "words": [{"start": 100.5, "end": 101.0, "word": " hi"}]}]


def test_retry_uses_full_run_options():
    opts = whisper_options(0.25, 8, True, True)
    assert opts["vad_parameters"] == {"threshold": 0.25} and opts["beam_size"] == 8
    assert opts["condition_on_previous_text"] is False and opts["hallucination_silence_threshold"] == 2.0
    assert "hotwords" in opts and "initial_prompt" not in opts
    assert "hotwords" not in whisper_options(0.4, 5, False, True)


def test_read_clip(tmp_path):
    path = tmp_path / "a.wav"
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
        wf.writeframes(b"\x00\x40" * 16000 * 3)  # 3 s
    samples, offset = read_clip(path, 1.0, 2.5)
    assert len(samples) == 24000 and offset == 1.0 and abs(float(samples[0]) - 0.5) < 1e-6


def test_turns_saved_and_skips_per_transcript(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    db.save_diarization_turns("run1", [{"start": 0, "end": 1.5, "speaker_id": "SPEAKER_00"}, {"start": 2, "end": 2, "speaker_id": "X"}])
    assert db.diarization_turns("run1") == [{"start": 0.0, "end": 1.5, "speaker_id": "SPEAKER_00"}]
    assert db.diarization_turns("other") == []
    db.add_name_review_run_skips("run1", [("Corin", "Iris"), ("Corin", "Iris")])
    assert db.name_review_run_skips("run1") == [("Corin", "Iris")] and db.name_review_run_skips("run2") == []
    db.close()


def test_recheck_reports_turn_labels():
    from app.speaker_recheck import recheck_segments
    segs = [{"start": 0, "end": 4, "text": "hi", "speaker_id": "P1", "speaker_confirmed": True}]
    turns = [{"start": 0, "end": 4, "speaker_id": "SPEAKER_07"}]
    _, _, report = recheck_segments(segs, turns, {"P1": {"role": "Player", "player": "Lorne"}})
    assert report["turn_labels"] == {"SPEAKER_07": "P1"}
