from app.range_merge import build_slots, apply_choices, preview_speakers, KEEP, NEW


def seg(i, a, b, text, sid="SPEAKER_00", reviewed=False):
    return {"_edit_id": i, "start": a, "end": b, "text": text, "speaker_id": sid, "speaker_confirmed": reviewed,
            "confirmed_voice_sample": False, "words": []}


CURRENT = [seg("a", 0, 5, "before"), seg("b", 10, 12, "garbled", "SPEAKER_01"), seg("d", 30, 32, "after", "SPEAKER_02")]
NEW_SEGS = [{"start": 10.0, "end": 12.0, "text": "clear words"}, {"start": 18.0, "end": 21.0, "text": "lost speech"}]


def test_preview_matches_automatic_choice():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    assert [preview_speakers(s, CURRENT) for s in slots] == [["SPEAKER_01"], ["SPEAKER_01"]]   # hole: nearest line (mid 11 s vs 31 s)
    turns = [{"start": 17.0, "end": 22.0, "speaker_id": "SPEAKER_05"}]
    assert preview_speakers(slots[1], CURRENT, turns) == ["SPEAKER_05"]


def test_picked_speaker_wins_and_is_reported():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    ids = iter(["n1", "n2"])
    merged, summary = apply_choices(CURRENT, slots, [NEW, NEW], speakers=[None, "SPEAKER_02"], new_id=lambda: next(ids))
    by_id = {s["_edit_id"]: s for s in merged}
    assert by_id["n1"]["speaker_id"] == "SPEAKER_01" and by_id["n2"]["speaker_id"] == "SPEAKER_02"
    assert not by_id["n2"]["speaker_confirmed"]
    assert summary["new_ids"] == ["n1", "n2"] and summary["speakers_from"].startswith("your choice (1)")


def test_picked_speaker_ignored_for_kept_rows():
    slots = build_slots(CURRENT, NEW_SEGS, 9.8, 25.0)
    merged, summary = apply_choices(CURRENT, slots, [KEEP, KEEP], speakers=["SPEAKER_02", "SPEAKER_02"])
    assert merged == CURRENT and summary["new_ids"] == []
