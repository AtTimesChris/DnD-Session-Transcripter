"""v2.83: people talking over each other: the stretches, the filter, and Match voices being careful there."""
import json

import numpy as np

from app import crosstalk as ct
from app import line_voice as lv


def test_stretches_from_frames_and_the_share_of_a_line():
    assert ct.from_frames([False, True, True, False, True], 0.5) == [(0.5, 1.5), (2.0, 2.5)]
    assert ct.tidy([(3, 4), (1, 2), (1.5, 2.5), (5, 5)]) == [(1.0, 2.5), (3.0, 4.0)]
    spans = [(1.0, 2.5), (3.0, 4.0)]
    assert ct.share(spans, 2.0, 4.0) == 0.75 and ct.share(spans, 4.0, 6.0) == 0 and ct.share(spans, 1.2, 1.4) == 1
    assert ct.share(None, 0, 1) == 0 and ct.share(spans, 2, 2) == 0


def test_two_lines_at_one_moment_are_hardly_ever_one_person():
    # the second line is only just more like person 0, who is clearly speaking in the first
    out = ct.not_the_same([[0.95, 0.05], [0.55, 0.45]], [(0, 2), (1, 3)])
    assert out[0].argmax() == 0 and out[1].argmax() == 1 and np.allclose(out.sum(axis=1), 1)
    apart = ct.not_the_same([[0.95, 0.05], [0.55, 0.45]], [(0, 1), (1, 3)])   # one after the other: nothing to say
    assert np.allclose(apart, [[0.95, 0.05], [0.55, 0.45]])
    assert ct.not_the_same([[0.6, 0.4]], [(1, 3)], [((0, 2), 0)])[0].argmax() == 1   # beside a Reviewed line
    # a long line going on over several short ones counts for each of them
    long = ct.not_the_same([[0.99, 0.01], [0.5, 0.5], [0.55, 0.45]], [(0, 10), (1, 2), (8, 9)])
    assert long[1].argmax() == 1 and long[2].argmax() == 1


def _rows(spread=0.6):
    rng = np.random.default_rng(1)
    base = {"Robin": rng.normal(size=32), "Sam": rng.normal(size=32)}
    made = lambda who, n: lv.fingerprint(base[who] + rng.normal(size=32) * n, base[who] + rng.normal(size=32) * n)
    vectors, own = {}, []
    for i in range(40):
        who = "Robin" if i % 2 else "Sam"; k = ("r", (i * 1000, i * 1000 + 900)); vectors[k] = made(who, spread); own.append((k, who))
    k = ("r", (100000, 102000)); mix = (base["Robin"] + base["Sam"]) / 2 + 0.08 * (base["Robin"] - base["Sam"])
    vectors[k] = lv.fingerprint(mix, mix)
    return vectors, own, {"x": k}


def test_match_voices_is_less_sure_where_people_talk_at_once():
    vectors, own, lines = _rows()
    plain, over = (lv.recognise(vectors, own, [], lines, o)["x"] for o in (None, [(100.5, 101.5)]))
    assert plain[0] == over[0] and 0.5 < over[1] < plain[1]
    assert lv.recognise(vectors, own, [], lines, [(101.9, 103)])["x"] == plain   # a tenth of the line: as before
    # a Reviewed line of the same person over it speaks against them
    beside = lv.recognise({**vectors, ("r", (100200, 101800)): vectors[own[1][0]]}, own + [(("r", (100200, 101800)), plain[0])], [], lines)["x"]
    assert beside[0] != plain[0] or beside[1] < plain[1]


def test_the_worker_listens_for_talk_over_once(tmp_path, monkeypatch):
    import wave

    import app.media
    from app.voice_match_worker import VoiceMatchWorker
    monkeypatch.setattr(app.media, "normalise_audio", lambda src, wav, emit: wav)
    (tmp_path / "processed_audio").mkdir()
    with wave.open(str(tmp_path / "processed_audio" / "r.wav"), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\1\0" * 16000)
    vectors, own, lines = _rows()
    asked = []

    def run(overlaps, find):
        w = VoiceMatchWorker(str(tmp_path), "r", "a", lines, own, [], vectors, embedder=lambda x: x, overlaps=overlaps, find_overlaps=find)
        out, bad = [], []
        w.finished.connect(out.append); w.failed.connect(bad.append); w.run()
        assert not bad
        return out[0]

    def find(samples):
        asked.append(len(samples)); return [(100.5, 101.5)]
    assert run(None, find)["overlaps"] == [(100.5, 101.5)] and asked == [16000]
    assert run([], find)["overlaps"] == [] and len(asked) == 1   # known: nobody talks over anybody

    def broken(samples):
        raise ValueError("no")
    got = run(None, broken)
    assert got["overlaps"] is None and got["found"]["x"]   # a help, not a must


def test_kept_in_the_database_and_shown_by_the_filter(tmp_path):
    from PySide6.QtWidgets import QApplication

    from app.database import Database
    from app.transcript_editor import TranscriptEditor
    qt = QApplication.instance() or QApplication([])
    db = Database(str(tmp_path / "t.sqlite3"))
    assert db.overlaps("rec") is None
    with db.conn:
        db.conn.execute("PRAGMA foreign_keys=OFF")
    db.save_overlaps("rec", [(1.0, 2.0)]); db.save_overlaps("rec", None)
    assert db.overlaps("rec") == [(1.0, 2.0)]
    segs = [{"start": 0.0, "end": 1.0, "text": "one", "_edit_id": "a"}, {"start": 1.0, "end": 2.5, "text": "two", "_edit_id": "b"},
            {"start": 1.2, "end": 2.0, "text": "three", "_edit_id": "c", "speaker_confirmed": True, "speaker_id": "S1"}]
    run = {"id": "run", "recording_id": "rec", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": "{}",
           "model_name": "m", "device": "cpu", "metadata_json": "{}", "text_content": ""}
    ed = TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db)
    ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("over")); ed.apply_speaker_filter(); qt.processEvents()
    assert [r for r in range(ed.table.rowCount()) if not ed.table.isRowHidden(r)] == [1]   # the Reviewed one is done
    ed.close()


def test_every_session_is_listened_to_once(tmp_path):
    import wave

    from app.voice_match_worker import talk_over_in
    (tmp_path / "processed_audio").mkdir()
    with wave.open(str(tmp_path / "processed_audio" / "r.wav"), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\1\0" * 800)
    assert talk_over_in(str(tmp_path), ["gone", "r"], load=lambda: lambda x: [(0, len(x))]) == {"r": [(0, 800)]}

    def broken():
        raise RuntimeError("no model")
    assert talk_over_in(str(tmp_path), ["r"], load=broken) == {}
