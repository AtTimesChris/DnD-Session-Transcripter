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
    w._diarization_last_error = False; w._diarization_cancelled = False; w._voice_follow = (run_id, ("_match_voices_after",))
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
    w._diarization_last_error = w._diarization_cancelled = False; w._voice_follow = (run_id, ("_match_voices_after",))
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
    w._diarization_last_error = why == "failed"; w._diarization_cancelled = why == "cancelled"; w._voice_follow = (run_id, ("_match_voices_after",))
    w.on_diarization_thread_finished()
    assert w.diarization_thread is None and not db.meta_get(f"voice_match|{run_id}")


def test_stopping_it_keeps_the_transcript(window, app, ear, monkeypatch):   # noqa: F811
    from app import voice_match_worker as v
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp); w.config["match_voices_after_identify"] = True
    rec, run_id = _run(w, db, tmp); _wav(tmp, rec, 70)
    monkeypatch.setattr(v.VoiceMatchWorker, "_load", lambda self: (lambda x: (time.sleep(.05), _ear(x))[1]))
    before = db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0]
    w._diarization_last_error = w._diarization_cancelled = False; w._voice_follow = (run_id, ("_match_voices_after",))
    w.on_diarization_thread_finished(); w.cancel_diarization(); _wait(w, app)
    assert db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0] == before


class _Listener:
    """Stands in for RangeTranscriptionWorker: says "left door" in every clip."""

    def __new__(cls, *args, clips=(), **kw):
        from PySide6.QtCore import QObject, Signal

        class W(QObject):
            progress = Signal(str); finished = Signal(str); failed = Signal(str)

            def stop(self):
                pass
            cancel = stop

            def run(self):
                word = lambda t, a: {"word": " " + t, "start": a, "end": a + .2, "probability": .9}
                self.finished.emit(json.dumps({"clips": [{"clip_start": round(a, 2), "clip_end": b, "segments": [{"words": [word("left", a + .5), word("door", a + .8)]}]} for a, b in clips]}))
        return W()


def test_missed_speech_is_listened_for_and_kept(window, app, ear, monkeypatch):   # noqa: F811
    import app.range_transcribe as rt
    monkeypatch.setattr(rt, "RangeTranscriptionWorker", _Listener)
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp); w.config["match_voices_after_identify"] = True; w.config["missed_speech_after_identify"] = True
    rec, run_id = _run(w, db, tmp); _wav(tmp, rec, 80)
    db.save_diarization_turns(run_id, [{"start": 66.0, "end": 67.5, "speaker_id": "S1"}, {"start": 30.1, "end": 30.9, "speaker_id": "S0"}])
    w._diarization_last_error = w._diarization_cancelled = False; w._voice_follow = (run_id, ("_match_voices_after", "_missed_after"))
    lines = len(json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0]))
    w.on_diarization_thread_finished(); _wait(w, app)
    heard = json.loads(db.meta_get(f"missed_speech|{run_id}"))
    assert [(h["text"], h["group"]) for h in heard] == [("left door", "S1")] and db.meta_get(f"voice_match|{run_id}")
    assert len(json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])) == lines   # nothing added
    db.meta_set(f"missed_speech|{run_id}", "[]"); w._voice_follow = (run_id, ("_missed_after",)); w.on_diarization_thread_finished()
    assert w.diarization_thread is None and db.meta_get(f"missed_speech|{run_id}") == "[]"   # what you took off the list does not come back
    assert w._voice_follow is None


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


def test_a_folder_of_ai_points_for_several_sessions(window, app, tmp_path, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    w, db, tmp = window
    rec, run_id = _run(w, db, tmp); db.set_recording_title(rec, "Night One"); db.save_player_characters(w.current_campaign_id, {"Sam": "Lyra Vale"})
    folder = tmp / "points"; folder.mkdir()
    (folder / "night one.txt").write_text("0:00:05 | Did | Lyrra | Lyrra runs.\n0:00:09 | Did | Party | They rest.\n9:00:00 | Did | Lira | Too late.", encoding="utf-8")
    (folder / "Other.txt").write_text("0:00:05 | Did | X | X.", encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(folder)); monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    w.load_points_folder()
    points = db.session_points(rec)
    assert [(p["who"], p["text"], p["state"], p["source"]) for p in points] == [("Lyra Vale", "Lyra runs.", "suggested", "ai"), ("Party", "They rest.", "suggested", "ai")]
    db.update_session_points({points[0]["id"]: {"state": "kept"}}); w.load_points_folder()
    assert [p["state"] for p in db.session_points(rec)] == ["kept", "suggested"]
    w.refresh_recordings(); w.recording_table.selectRow(0); w.open_points()
    import time as t
    end = t.time() + 5
    while t.time() < end and not any(getattr(e, "_points_win", None) for e in w._open_editors):
        app.processEvents()
    ed = w._open_editors[0]; assert len(ed._points_win.rows) == 2
    ed._discard_unsaved = True; ed.reject()


def test_every_session_at_once_from_the_kept_voices(window, app, ear, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QMessageBox
    import numpy as np
    from app import line_voice as lv
    w, db, tmp = window
    rec, run_id = _run(w, db, tmp)
    asked, answer = [], [QMessageBox.No]
    monkeypatch.setattr(QMessageBox, "question", lambda _p, _t, text, *a, **k: (asked.append(text), answer[0])[1])
    monkeypatch.setattr(QMessageBox, "information", lambda _p, _t, text, *a, **k: asked.append(text))
    read = lambda: {s["_edit_id"]: s["speaker_id"] for s in json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])}
    w.match_voices_everywhere()
    assert "No line would change" in asked[-1] and "use Match voices in its editor once" in asked[-1]   # never listened to
    segs = json.loads(db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_id,)).fetchone()[0])
    from test_v282_match_voices import voice
    rng = np.random.default_rng(1)
    db.save_line_voices({(rec, lv.line_key(s)): lv.pack(voice(int(s["start"]) % 2) + rng.normal(0, .02, 8).astype("float32")) for s in segs})
    before = read(); w.match_voices_everywhere()
    assert "3 sure, 0 likeliest" in asked[-1] and read() == before   # No: nothing changed
    # edits that were not saved yet: left alone; and a version that changed while the question was there too
    w.config["backups_dir"] = str(tmp / "bk"); draft = tmp / "bk" / "transcript_drafts" / f"{run_id}.json"; draft.parent.mkdir(parents=True); draft.write_text("{}")
    w.match_voices_everywhere(); assert "not saved" in asked[-1] and draft.exists(); draft.unlink()

    def meanwhile(_p, _t, text, *_a, **_k):
        db.conn.execute("UPDATE transcript_runs SET segments_json=segments_json||' ' WHERE id=?", (run_id,)); return QMessageBox.Yes
    with monkeypatch.context() as m:
        m.setattr(QMessageBox, "question", meanwhile); w.match_voices_everywhere()
    assert read() == before
    answer[0] = QMessageBox.Yes; w.match_voices_everywhere(); now = read()
    assert [now[k] for k in "abcd"] == ["S0", "S1", "S0", "S0"] and db.transcript_edit_history_count(run_id) >= 1
    w.match_voices_everywhere(); assert "No line would change" in asked[-1]
