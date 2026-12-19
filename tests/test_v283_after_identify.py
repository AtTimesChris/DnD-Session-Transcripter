"""v2.83: Match voices by itself after Identify speakers, and the order to check lines in. Made-up people; a simple voice model."""
import json
import time

import pytest

pytest.importorskip("sklearn")

from app import doubt
from test_v266_main_window import app, window   # noqa: F401  (fixtures)
from test_v282_match_voices import _ear, _wav, line

MAP = {"S0": {"role": "DM", "player": "Robin"}, "S1": {"role": "Player", "player": "Sam"}, "S2": {"role": "Unknown", "player": ""}}


def _run(w, db, tmp, reviewed=True):
    rec = db.add_recording(w.current_campaign_id, _blank(tmp))
    rec = rec if isinstance(rec, str) else db.recordings(w.current_campaign_id)[-1]["id"]
    # even seconds are Robin's voice, odd ones Sam's; the last four lines were given the wrong way round or to nobody
    segs = [dict(line(f"e{s}", s + .1, "S0" if s % 2 == 0 else "S1", reviewed, .8)) for s in range(56)]
    segs += [line("a", 60.1, "S1", False, .8), line("b", 61.1, "S0", False, .8), line("c", 62.1, "S2", False, .8), line("d", 63.1, "S0", True, .8)]
    run_id = db.save_transcript(rec, "en", "probe", "x", json.dumps(segs))
    db.update_transcript_run(run_id, "x", json.dumps(segs), json.dumps(MAP))
    return rec, run_id


def _blank(tmp):
    p = tmp / "one.wav"; p.write_bytes(b"RIFF"); return str(p)


@pytest.fixture
def ear(tmp_path, monkeypatch):
    import app.media
    from app import voice_match_worker as v
    monkeypatch.setattr(app.media, "normalise_audio", lambda src, wav, emit: wav)
    monkeypatch.setattr(v.VoiceMatchWorker, "_load", lambda self: _ear)


def _wait(w, app):
    end = time.time() + 20
    while w.diarization_thread is not None and time.time() < end:
        app.processEvents(); time.sleep(.01)
    assert w.diarization_thread is None


def test_lines_get_the_person_their_voice_fits(window, app, ear):   # noqa: F811
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp)
    rec, run_id = _run(w, db, tmp); _wav(tmp, rec, 70)
    w._diarization_last_error = False; w._diarization_cancelled = False; w._voice_follow = run_id
    w.on_diarization_thread_finished()
    assert w.diarization_thread is not None and w._audio_worker_running()   # still counts as busy
    _wait(w, app)
    now = {s["_edit_id"]: s for s in json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])}
    assert [now[k]["speaker_id"] for k in "abc"] == ["S0", "S1", "S0"] and not any(now[k]["speaker_confirmed"] for k in "abc")
    assert now["d"]["speaker_id"] == "S0"   # Reviewed: never changed, though its voice is Sam's
    assert set(json.loads(db.meta_get(f"voice_match|{run_id}"))) == {"a", "b", "c"}
    assert db.transcript_edit_history_count(run_id) >= 1 and w._voice_follow is None


def test_a_transcript_never_opened_gets_line_ids_first(window, app, ear):   # noqa: F811
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp); w.config["match_voices_after_identify"] = True
    rec, run_id = _run(w, db, tmp); _wav(tmp, rec, 70)
    segs = json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])
    for s in segs:
        s.pop("_edit_id")
    db.conn.execute("UPDATE transcript_runs SET segments_json=? WHERE id=?", (json.dumps(segs), run_id)); db.conn.commit()
    w._diarization_last_error = w._diarization_cancelled = False; w._voice_follow = run_id
    w.on_diarization_thread_finished(); _wait(w, app)
    now = json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])
    assert all(s["_edit_id"] for s in now) and [s["speaker_id"] for s in now[-4:]] == ["S0", "S1", "S0", "S0"]


@pytest.mark.parametrize("why", ["off", "nobody", "failed", "cancelled"])
def test_it_is_left_out_when_it_should_be(window, app, ear, why):   # noqa: F811
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp); w.config["match_voices_after_identify"] = why != "off"
    rec, run_id = _run(w, db, tmp, reviewed=why != "nobody"); _wav(tmp, rec, 70)
    if why == "nobody":
        db.conn.execute("UPDATE transcript_runs SET segments_json=replace(segments_json,'\"speaker_confirmed\": true','\"speaker_confirmed\": false')")
    w._diarization_last_error = why == "failed"; w._diarization_cancelled = why == "cancelled"; w._voice_follow = run_id
    w.on_diarization_thread_finished()
    assert w.diarization_thread is None and not db.meta_get(f"voice_match|{run_id}")


def test_stopping_it_keeps_the_transcript(window, app, ear, monkeypatch):   # noqa: F811
    from app import voice_match_worker as v
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp); w.config["match_voices_after_identify"] = True
    rec, run_id = _run(w, db, tmp); _wav(tmp, rec, 70)
    monkeypatch.setattr(v.VoiceMatchWorker, "_load", lambda self: (lambda x: (time.sleep(.05), _ear(x))[1]))
    before = db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0]
    w._diarization_last_error = w._diarization_cancelled = False; w._voice_follow = run_id
    w.on_diarization_thread_finished(); w.cancel_diarization(); _wait(w, app)
    assert db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0] == before


def test_the_doubtful_lines_come_first():
    def seg(i, *ps, reviewed=False):
        return {"_edit_id": f"e{i}", "start": float(i), "end": i + 1.0, "speaker_confirmed": reviewed, "text": "x", "words": [{"word": "word", "probability": p} for p in ps]}
    lines = [seg(1, .1, .2, .9), seg(2, .99, .98), seg(3, .6, .9), seg(4, .97, .96), seg(5, .3, .5), seg(6, .99, .99), seg(7, .2, .3, reviewed=True), seg(8, .95, .9),
             seg(9, .98, .99), seg(10, .9, .95), dict(seg(11), words=[])]
    assert doubt.chance_wrong(lines[0]) > .3 > .15 > doubt.chance_wrong(lines[1]) and doubt.chance_wrong(lines[10]) is None
    order = doubt.check_order(lines)
    assert order["first"] == {"e1", "e5"} and "e3" in order["next"] and {"e2", "e6", "e9"} <= order["rest"]
    assert not any({"e7", "e11"} & ids for ids in order.values())
    lines[0]["speaker_confirmed"] = True   # ticking one does not move the others
    assert doubt.check_order(lines)["first"] == {"e5"}


def test_the_editor_shows_them(app, tmp_path):   # noqa: F811
    from test_v264_usability import _editor
    words = lambda p: [{"word": "hello", "probability": p}]
    segs = [dict(line(f"l{i}", i * 2, "S1"), words=words(p)) for i, p in enumerate([.1, .99, .95, .5, .98, .97, .99, .96, .94, .99])]
    ed = _editor(tmp_path, segs, MAP)
    try:
        shown = lambda: [ed._row_edit_id(r) for r in range(ed.table.rowCount()) if not ed.table.isRowHidden(r)]
        seen = {}
        for key in ("first", "next", "rest"):
            ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData(f"check:{key}")); ed.apply_speaker_filter(); seen[key] = shown()
        ids = [s["_edit_id"] for s in ed._read_rows()]
        assert ids[0] in seen["first"] and ids[3] in seen["first"] and ids[1] in seen["rest"] and sorted(sum(seen.values(), [])) == sorted(ids)
    finally:
        ed._discard_unsaved = True; ed.reject()
