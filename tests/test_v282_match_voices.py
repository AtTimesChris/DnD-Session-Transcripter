"""v2.82 (B1): Match voices. Made-up people and lines; the voice model is replaced by a simple one."""
import json
import wave

import numpy as np
import pytest

pytest.importorskip("sklearn")

from app import line_voice as lv
from test_v264_usability import _editor, app   # noqa: F401  (app is a fixture)

MAP = {"S0": {"role": "DM", "player": "Robin"}, "S1": {"role": "Player", "player": "Sam"}, "S2": {"role": "Unknown", "player": ""}}


def line(eid, start, sid="", reviewed=False, length=1.0, text="hello"):
    return {"_edit_id": eid, "start": float(start), "end": float(start) + length, "speaker_id": sid, "speaker_confirmed": reviewed, "text": text}


def voice(n, wobble=0.0):
    v = np.zeros(8, dtype="float32"); v[n] = 1; v[7] = wobble
    return v


def test_only_reviewed_lines_with_a_player_are_learned_from():
    segs = [line("a", 1, "S0", True), line("b", 3, "S1"), line("c", 5, "S2", True), line("d", 7, "S1", True, length=0.0)]
    assert lv.reviewed_lines(segs, MAP) == [((1000, 2000), "Robin")]


def test_fingerprints_survive_being_kept():
    v = lv.fingerprint(voice(1) * 5, voice(2))
    assert np.allclose(np.linalg.norm(v), 1) and np.allclose(lv.unpack(lv.pack(v)), v, atol=1e-3)
    assert lv.fingerprint(voice(1) * 0, voice(2)) is None


def _learned():
    vectors, own = {}, []
    for n, who in enumerate(("Robin", "Sam")):
        for k in range(8):
            key = ("rec", (n * 100000 + k * 1000, n * 100000 + k * 1000 + 900))
            vectors[key] = voice(n, k / 20); own.append((key, who))
    vectors[("rec", (1, 2))], vectors[("rec", (3, 4))] = voice(1), (voice(0) + voice(1)) / 2
    return vectors, own, {"x": ("rec", (1, 2)), "y": ("rec", (3, 4)), "z": ("rec", (5, 6))}


def test_a_voice_is_recognised_and_a_mixed_one_is_unsure():
    vectors, own, lines = _learned()
    found = lv.recognise(vectors, own, [], lines)
    assert found["x"][0] == "Sam" and found["x"][1] > 0.8
    assert found["y"][1] < 0.7 and "z" not in found                    # z has no fingerprint
    assert lv.recognise(vectors, own[:8], [], lines) == {}             # one person only: nothing to compare with
    other = [(k, w.upper()) for k, w in own]
    assert lv.recognise(vectors, own[:0], other, lines)["x"][0] == "SAM"


def test_reviewed_lines_and_unsure_voices_are_left_alone():
    segs = [line("a", 1, "S0"), line("b", 3, "S0", True), line("c", 5, "S1"), line("d", 7, "S0")]
    found = {"a": ("Sam", 0.95), "b": ("Sam", 0.99), "c": ("Sam", 0.99), "d": ("Sam", 0.7)}
    ids, new = lv.speaker_for({"Sam"}, segs, MAP)
    assert (ids["sam"], new) == ("S1", {})
    assert [c["edit_id"] for c in lv.changes(segs, found, ids)] == ["a"]
    assert [c["edit_id"] for c in lv.changes(segs, found, ids, 0.6)] == ["a", "d"]
    assert [s["_edit_id"] for s in segs if lv.is_unsure(s, found)] == ["d"]


def test_someone_not_in_the_mapping_gets_a_new_speaker():
    ids, new = lv.speaker_for({"Sam", "Alex"}, [], {**MAP, "SPEAKER_00": {}}, {"alex": "DM"})
    assert ids["alex"] == "SPEAKER_01" and new["SPEAKER_01"]["player"] == "Alex" and new["SPEAKER_01"]["role"] == "DM"


def _wav(folder, rec, seconds):
    (folder / "processed_audio").mkdir(exist_ok=True)
    t = np.arange(seconds * 16000) / 16000
    loud = np.where((t % 2) < 1, 8000, 16000)          # even seconds one "voice", odd seconds the other
    with wave.open(str(folder / "processed_audio" / f"{rec}.wav"), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(loud.astype("<i2").tobytes())


def _ear(x):
    return voice(0) if x[len(x) // 2] < 0.35 else voice(1)


def test_the_worker_listens_once_and_names_the_lines(tmp_path, monkeypatch):
    import app.media
    from app.voice_match_worker import VoiceMatchWorker
    monkeypatch.setattr(app.media, "normalise_audio", lambda src, wav, emit: wav)
    _wav(tmp_path, "rec", 40)
    key = lambda s: ("rec", (s * 1000 + 100, s * 1000 + 900))
    own = [(key(s), "Robin" if s % 2 == 0 else "Sam") for s in range(16)]
    heard = []

    def ear(x):
        heard.append(len(x)); return _ear(x)

    def run(known):
        w = VoiceMatchWorker(str(tmp_path), "rec", "a", {"p": key(30), "q": key(31)}, own, [(("gone", (0, 900)), "Sam")], known, embedder=ear)
        out, bad = [], []
        w.finished.connect(out.append); w.failed.connect(bad.append); w.run()
        assert not bad
        return out[0]
    first = run({})
    assert first["found"]["p"][0] == "Robin" and first["found"]["q"][0] == "Sam"
    assert len(first["new"]) == 18 and not any(k[0] == "gone" for k in first["new"])   # that audio is not there: left out
    heard.clear()
    again = run({k: lv.unpack(v) for k, v in first["new"].items()})
    assert heard == [] and again["found"]["p"][0] == "Robin"


def test_fingerprints_and_reviewed_versions_in_the_database(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite3"))
    cols = [r[1] for r in db.conn.execute("pragma table_info(line_voices)")]
    assert cols == ["recording_id", "start_ms", "end_ms", "vector"]
    db.conn.execute("insert into campaigns(id,name,created_at,updated_at) values('c','C','','')") if "updated_at" in [
        r[1] for r in db.conn.execute("pragma table_info(campaigns)")] else db.conn.execute("insert into campaigns(id,name,created_at) values('c','C','')")
    for rec in ("r1", "r2"):
        db.conn.execute("insert into recordings(id,campaign_id,original_path,filename,imported_at) values(?,?,?,?,'')", (rec, "c", rec, rec))
    for rid, rec, n in (("a", "r1", 9), ("b", "r1", 30), ("c", "r2", 2)):
        db.conn.execute("insert into transcript_runs(id,recording_id,segments_json,created_at,reviewed_count) values(?,?,?,'',?)",
                        (rid, rec, json.dumps([{"text": rid}]), n))
    db.conn.commit()
    db.save_line_voices({("r1", (1, 2)): b"xy"})
    assert db.line_voices(["r1", "r2"]) == {("r1", (1, 2)): b"xy"}
    assert [(r, s[0]["text"]) for r, s, _m in db.reviewed_versions("c")] == [("r1", "b")]
    assert [s[0]["text"] for _r, s, _m in db.reviewed_versions("c", "b")] == ["a"]
    assert db.reviewed_versions("other") == [] and len(db.reviewed_versions("other", "", True)) == 1
    db.conn.close()


def test_the_window_and_applying_in_the_editor(app, tmp_path):   # noqa: F811
    segs = [line("a", 1, "S0"), line("b", 3, "S0", True), line("c", 5, "S0"), line("d", 7, "S0")]
    ed = _editor(tmp_path, segs, MAP)
    kept = {}

    class Db:
        meta_set = staticmethod(kept.__setitem__)
        meta_get = staticmethod(kept.get)
        saved = []

        def save_line_voices(self, v):
            self.saved.append(v)
    real, ed.name_db = ed.name_db, Db()
    try:
        rows = {s["text"] + str(s["start"]): s["_edit_id"] for s in ed._read_rows()}
        a, b, c, d = (rows[f"hello{t}.0"] for t in (1, 3, 5, 7))
        ed._voice_request = {"roles": {"alex": "Player"}, "lines": 3, "own": 1, "others": 20}
        ed._voices_finished({"found": {a: ("Sam", 0.97), c: ("Alex", 0.95), d: ("Sam", 0.7)}, "new": {("r", (1, 2)): b"x"}, "seconds": 1.0})
        win = ed._voice_win
        assert Db.saved and win.table.rowCount() == 2 and win.table.item(0, 2).text() == "Sam"
        win.level.setCurrentIndex(2)
        assert win.table.rowCount() == 3
        from PySide6.QtCore import Qt
        win.table.item(2, 0).setCheckState(Qt.Unchecked)
        win.accept()
        now = {s["_edit_id"]: s for s in ed._read_rows()}
        assert now[a]["speaker_id"] == "S1" and now[b]["speaker_id"] == "S0" and now[d]["speaker_id"] == "S0"
        alex = now[c]["speaker_id"]
        assert ed.speaker_map[alex]["player"] == "Alex" and not now[a]["speaker_confirmed"]
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("voice")); ed.apply_speaker_filter()
        shown = [ed._row_edit_id(r) for r in range(ed.table.rowCount()) if not ed.table.isRowHidden(r)]
        assert shown == [d]
        ed.undo()
        assert {s["speaker_id"] for s in ed._read_rows()} == {"S0"}
    finally:
        ed.name_db = real
        ed._discard_unsaved = True; ed.close()
