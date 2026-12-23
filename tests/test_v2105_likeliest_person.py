"""v2.105: Match voices gives the unsure lines their likeliest person too; they stay in the list of doubtful ones. Made-up people."""
import json

import pytest

from app import line_voice as lv
from test_v266_main_window import app, window   # noqa: F401  (fixtures)
from test_v282_match_voices import MAP, line

IDS = {"robin": "S0", "sam": "S1"}


def found_of(hits, second=None):
    f = lv.Found(hits); f.second = second or {}; f.people = {"robin", "sam"}
    return f


def given(segs, hits, mapping=MAP, ids=IDS, **more):
    return {c["edit_id"]: c["to"] for c in lv.fill(segs, found_of(hits), ids, mapping, **more)}


def test_an_unsure_line_gets_its_likeliest_person_and_stays_doubtful():
    segs = [line("a", 1, "S0"), line("b", 3, "S0"), line("c", 5, "S1"), line("d", 7, "S0", True), line("e", 9, "")]
    hits = {"a": ("Sam", 0.97), "b": ("Sam", 0.55), "c": ("Sam", 0.4), "d": ("Sam", 0.6), "e": ("Robin", 0.5)}
    assert given(segs, hits) == {"a": "S1", "b": "S1", "e": "S0"}          # c is Sam's already, d is Reviewed
    now = dict(segs[1], speaker_id="S1"); assert lv.is_unsure(now, found_of(hits))
    assert given(segs, hits, blanks=False) == {"a": "S1", "b": "S1"}        # "Leave lines under 1 second Unknown"
    assert [c["edit_id"] for c in lv.changes(segs, found_of(hits), IDS)] == ["a"]   # the sure ones: as before


def test_somebody_you_named_whom_the_voices_never_learned_keeps_their_lines():
    mapping = {**MAP, "S3": {"role": "Guest", "player": "Alex"}}; segs = [line("a", 1, "S3"), line("b", 3, "S3"), line("c", 5, "S1")]
    assert given(segs, {"a": ("Sam", 0.6), "b": ("Sam", 0.95), "c": ("Robin", 0.6)}, mapping) == {"b": "S1"}   # nobody here is Robin's: see the next test


def test_a_guess_never_brings_in_somebody_who_is_not_here():
    segs = [line("a", 1, "S1"), line("b", 3, "S1")] + [line(f"r{n}", 10 + n, "S1") for n in range(5)]
    assert given(segs, {"a": ("Robin", 0.6)}) == {}
    sure = {f"r{n}": ("Robin", 0.95) for n in range(lv.LEAST_LINES)}
    assert len(sure) == 5 and "a" in given(segs, {"a": ("Robin", 0.6), **sure}) and "a" not in given(segs, {"a": ("Robin", 0.6), **dict(list(sure.items())[:4])})


@pytest.mark.parametrize("n, sure, kept", [(120, 20, True), (120, 80, False), (60, 5, False)])
def test_a_big_group_without_a_name_that_sounds_like_nobody_stays_together(n, sure, kept):
    segs = [line(f"g{k}", k * 2, "S2") for k in range(n)] + [line("x", 999, "S1")]
    hits = {f"g{k}": ("Sam", 0.95 if k < sure else 0.5) for k in range(n)}
    got = given(segs, hits); assert len(got) == (sure if kept else n)
    # after an earlier run only the unsure lines still have the group's id: what Identify speakers heard says how big it was
    turns = [{"start": s["start"], "end": s["end"], "speaker_id": s["speaker_id"]} for s in segs]
    later = [dict(s, speaker_id=got.get(s["_edit_id"], s["speaker_id"])) for s in segs]
    assert given(later, hits, turns=turns) == {}


def test_after_identify_speakers_the_version_is_saved_and_the_doubt_kept(window, app):   # noqa: F811
    from test_v283_after_identify import _run
    w, db, tmp = window; rec, run_id = _run(w, db, tmp); row = db.conn.execute("SELECT segments_json,speaker_map_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()
    segs, mapping = json.loads(row[0]), json.loads(row[1]); hits = {"a": ("Robin", 0.97), "b": ("Sam", 0.5), "c": ("Robin", 0.6), "d": ("Sam", 0.7)}
    assert w._save_voices(run_id, segs, mapping, found_of(hits), {}) == (1, 2, 3)
    now = {s["_edit_id"]: s for s in json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])}
    assert [now[k]["speaker_id"] for k in "abcd"] == ["S0", "S1", "S0", "S0"] and not any(now[k]["speaker_confirmed"] for k in "abc")   # d is Reviewed
    kept = json.loads(db.meta_get(f"voice_match|{run_id}")); assert [k for k in "abcd" if lv.is_unsure(now[k], kept)] == ["b", "c"]
    assert db.transcript_edit_history_count(run_id) >= 1   # the version before is kept


def test_the_window_offers_it_last(app):   # noqa: F811
    from app.review_windows import VoiceMatchDialog
    assert VoiceMatchDialog.LEVELS[0][1] == 0.9 and VoiceMatchDialog.LEVELS[-1][1] == 0.0
