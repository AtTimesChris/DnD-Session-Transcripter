"""v2.95: Transcript → Prepare other readings… for whole sessions from the main window (made-up lines; Whisper is played by a small function)."""
import json
import time

import pytest
from PySide6.QtWidgets import QMessageBox

from app import local_model
from app import other_readings as o
from app.readings_panel import keep, kept_for
from test_v266_main_window import app, window   # noqa: F401  (fixtures)


def session(w, db, tmp, name, n=30):
    p = tmp / f"{name}.wav"; p.write_bytes(b"RIFF")
    db.add_recording(w.current_campaign_id, str(p)); rec = next(r["id"] for r in db.recordings(w.current_campaign_id) if r["filename"] == f"{name}.wav")
    segs = [{"start": 3.0 * k, "end": 3.0 * k + 2, "text": f"Line {k} is wrong", "speaker_id": "S0", "words": [{"start": 3.0 * k + i * .4, "end": 3.0 * k + i * .4 + .3, "word": x, "probability": .9}
             for i, x in enumerate(f"Line {k} is wrong".split())]} for k in range(n)]
    return rec, db.save_transcript(rec, "en", "probe", "x", json.dumps(segs))


@pytest.fixture
def heard(monkeypatch):
    calls = type("Calls", (list,), {})()

    def listen(model, wav, part, stop=None, progress=None, batch=8):
        calls.append([j["id"] for j in part])
        if progress: progress("x")
        time.sleep(calls.takes if hasattr(calls, "takes") else 0.02)
        return {j["id"]: {"text": j["text"], "r": [[9.0, j["text"].replace("wrong", "right")]]} for j in part}
    monkeypatch.setattr(o, "listen", listen); monkeypatch.setattr(o.Reader, "_whisper", lambda self: (None, None))
    return calls


def choose(w, app, *recs):
    w.refresh_recordings() if hasattr(w, "refresh_recordings") else None
    w._select_recordings(list(recs)); app.processEvents(); assert set(w.selected_recording_ids()) == set(recs)


def wait(w, app):
    end = time.time() + 15
    while (w.diarization_thread is not None or getattr(w, "_readings_left", None)) and time.time() < end:
        app.processEvents(); time.sleep(.005)
    assert w.diarization_thread is None


def test_every_selected_session_is_read_and_kept(window, app, heard, monkeypatch):   # noqa: F811
    w, db, tmp = window; w.config["whisper_device"] = "cuda"
    a, run_a = session(w, db, tmp, "one"); b, run_b = session(w, db, tmp, "two", 400); asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *x, **k: asked.append(x[2]) or QMessageBox.Yes)
    text = db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_b,)).fetchone()[0]
    choose(w, app, a, b); w.prepare_readings(); assert w._audio_worker_running() and "430 lines of 2 session(s)" in asked[0]
    wait(w, app)
    assert len(kept_for(db, run_a)) == 30 and len(kept_for(db, run_b)) == 400 and len(heard) == 1 + 3   # saved piece by piece: 192 lines at a time
    assert db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (run_b,)).fetchone()[0] == text and not local_model._JOBS
    w.prepare_readings(); assert len(asked) == 1   # nothing is left to listen to
    # the editor finds them, also in a transcript never edited
    segs = json.loads(text); first = o.line_id(run_b, 0, segs[0]); assert o.better(kept_for(db, run_b)[first], "Line 0 is wrong")


def test_stop_keeps_what_was_heard_and_leaves_the_other_sessions(window, app, heard, monkeypatch):   # noqa: F811
    heard.takes = 0.5   # time to press Stop between two pieces, also on a busy PC
    w, db, tmp = window; w.config["whisper_device"] = "cuda"
    a, run_a = session(w, db, tmp, "one", 600); b, run_b = session(w, db, tmp, "two")
    monkeypatch.setattr(QMessageBox, "question", lambda *x, **k: QMessageBox.Yes)
    choose(w, app, a, b); w.prepare_readings(); end = time.time() + 5
    order = w._readings_left[0][0] if w._readings_left else None
    first = run_b if order == run_a else run_a
    while not kept_for(db, first) and time.time() < end: app.processEvents()
    w.diarization_worker.stop(); wait(w, app)
    assert w._voice_follow is None and w._readings_left == []
    if first == run_a:
        assert 0 < len(kept_for(db, run_a)) < 600 and kept_for(db, run_b) == {}


def test_what_the_editor_heard_is_not_lost(window):   # noqa: F811
    _w, db, _tmp = window
    keep(db, "r", {"a": {"text": "x", "r": []}}); assert set(keep(db, "r", {"b": {"text": "y", "r": []}})) == {"a", "b"} == set(kept_for(db, "r"))


def test_the_sheet_is_found_by_the_name_in_campaign_names(window):   # noqa: F811
    w, db, _tmp = window; c = w.current_campaign_id; url = "https://www.dndbeyond.com/characters/111"
    db.save_character_snapshot(c, "111", url, {"name": "Paladin Joe", "spells": ["Bless"]}); db.save_player_characters(c, {"Sam": "Thorn"})
    need = {r[1]: "" for r in db.conn.execute("PRAGMA table_info(campaign_dictionary)") if r[3] and r[4] is None}
    row = {**need, "id": "n", "campaign_id": c, "canonical_name": "Thorn", "category": "Character", "source_url": url}
    with db.conn:
        db.conn.execute(f"INSERT INTO campaign_dictionary({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    heads = o.heads_for(db, c, [{"speaker_id": "S1", "text": "Hello"}], {"S1": {"player": "Sam"}})
    assert "Thorn" in heads["S1"] and "Bless" in heads["S1"]


def test_what_whisper_invents_is_never_a_reading():
    assert o.distinct(["Thanks for watching!", "Please subscribe to my channel", "Gale is gone."], "Game's known.") == ["Gale is gone."]
    old = {"text": "Game's known.", "r": [[7.9, "Thank you for watching."], [1.0, "Gale is gone."]]}   # kept by an earlier version
    assert o.for_line(old, "Game's known.") == ["Gale is gone."] and not o.better(old, "Game's known.") and not o.matters(old, "Game's known.", {"watching"})
