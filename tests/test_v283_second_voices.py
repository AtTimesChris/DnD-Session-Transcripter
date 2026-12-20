"""v2.83: the second voice in talk-over: what is offered, the worker with stand-ins, what DiCoW is told, and the kept list."""
import numpy as np

from app import crosstalk as ct
from app import dicow
from app import missed_speech as ms

TURNS = [(0.0, 10.0, "A"), (2.0, 6.0, "B"), (12.0, 13.0, "B")]


def seg(a, b, text, sid, reviewed=False):
    return {"start": a, "end": b, "text": text, "speaker_id": sid, "speaker_confirmed": reviewed, "_edit_id": f"{a}"}


SEGS = [seg(0, 10, "The old tower leans over the river and it's dark", "S1"), seg(12, 13, "Fine by me", "S2", True)]


def test_where_and_who():
    assert ct.both_at_once(TURNS) == [(2.0, 6.0)]
    assert ct.both_at_once([(0, 1, "A"), (1, 2, "B")]) == []
    assert ct.pieces([(2.0, 6.0)], 60) == [0.0] and ct.pieces([(2.0, 3.0)], 60) == []
    assert ct.people(TURNS, SEGS) == {"A": "S1", "B": "S1"}   # under one long line all the time
    assert ct.people(TURNS, SEGS + [seg(2, 6, "I open the door", "S2", True)])["B"] == "S2"


def test_same_words_written_differently():
    assert ct.plain("It is dark, I do not like it") == ct.plain("It's dark, I don't like it")
    assert ct.plain("We are going to run") == ct.plain("we're gonna run")


def test_only_new_and_sure_lines_are_offered():
    heard = [(2.0, 4.0, "i open the red door", "B", -0.1), (3.0, 5.0, "the tower leans over", "B", -0.1),   # the transcript has the second
             (4.0, 5.0, "some mumbling here", "B", -0.9), (5.0, 5.5, "yes", "B", -0.1),                  # unsure; one word
             (2.1, 4.1, "i open the red store", "A", -0.3)]                                            # the same talk, heard worse
    out = ct.second_voice(heard, SEGS, {"A": "S1", "B": "S2"})
    assert [(h["text"], h["group"], h["little"], h["over"]) for h in out] == [("I open the red door", "S2", True, True)]


def test_kept_until_its_words_are_in_the_transcript():
    h = {"start": 2.0, "end": 4.0, "text": "I open the red door", "over": True}
    assert ms.still_missing([h], SEGS) == [h]                       # a line of someone else lies over it
    assert ms.still_missing([h], SEGS + [seg(2, 4, "I open the red door.", "S2")]) == []


def test_what_dicow_is_told():
    rows = dicow.who_speaks(TURNS, "B", 1.0, 25.0)
    assert rows.shape == (4, 1500) and (rows.sum(axis=0) == 1).all()
    assert rows[2, 0] == 1 and rows[3, 60] == 1 and rows[0, 500] == 1 and rows[1, 560] == 1   # only A, both, nobody, only B


def test_the_worker(tmp_path, monkeypatch):
    import wave

    import app.media
    from app.talk_over_worker import TalkOverWorker
    monkeypatch.setattr(app.media, "normalise_audio", lambda src, wav, emit: wav)
    (tmp_path / "processed_audio").mkdir()
    with wave.open(str(tmp_path / "processed_audio" / "r.wav"), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\1\0" * 16000 * 30)
    asked = []

    def writer(pieces):
        asked.append(len(pieces))
        return [[], [(2.0, 4.0, "i open the red door", -0.1)]]

    def run(turns, stop=False, **kw):
        w = TalkOverWorker(str(tmp_path), "r", "a", SEGS, turns, writer=writer, **kw)
        out, bad = [], []
        w.finished.connect(out.append); w.failed.connect(bad.append)
        if stop:
            w.stop()
        w.run()
        return out, bad
    out, bad = run(None, listener=lambda samples: TURNS)
    assert not bad and asked == [2] and out[0]["turns"] == TURNS and out[0]["heard"][0]["text"] == "I open the red door"
    assert run(TURNS)[0][0]["turns"] is None
    assert run(TURNS, stop=True) == ([], ["Stopped."])
    assert run([(0, 5, "A")])[0][0]["pieces"] == 0 and len(asked) == 2   # nobody at once: the model is not loaded


def test_turns_in_the_database(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite3"))
    with db.conn:
        db.conn.execute("PRAGMA foreign_keys=OFF")
    assert db.recording_turns("r") is None
    db.save_recording_turns("r", TURNS); db.save_recording_turns("r", None)
    assert db.recording_turns("r") == TURNS


def test_the_window_marks_them():
    from PySide6.QtWidgets import QApplication

    from app.review_windows import MissedSpeechDialog
    qt = QApplication.instance() or QApplication([])
    d = MissedSpeechDialog([{"start": 2.0, "end": 4.0, "text": "I open the red door", "group": "S2", "over": True, "little": True, "words": []}], lambda s: s, lambda t: "0:00:02")
    asked = []
    d.second_voices.connect(lambda: asked.append(1)); d.second_voices.emit()
    assert d.table.item(0, 1).text() == "\u21c4 S2" and asked and qt
    d.close()


def test_from_the_editor_to_the_list_and_into_the_transcript(tmp_path, monkeypatch):
    import json
    import time

    from PySide6.QtWidgets import QApplication, QMessageBox

    import app.dicow
    import app.talk_over_worker as tw
    from app.database import Database
    from app.transcript_editor import TranscriptEditor
    qt = QApplication.instance() or QApplication([])
    db = Database(str(tmp_path / "t.sqlite3"))
    with db.conn:
        db.conn.execute("PRAGMA foreign_keys=OFF")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (asked.append(a[2]), QMessageBox.Yes)[1])
    monkeypatch.setattr(app.dicow, "folder", lambda: None)
    line = {"start": 2.0, "end": 4.0, "text": "I open the red door", "group": "S2", "words": [], "little": True, "over": True}

    def run(self):
        assert self.download   # not on this PC: the question named the size
        self.finished.emit({"heard": [line], "turns": TURNS, "pieces": 1, "seconds": 1})
    monkeypatch.setattr(tw.TalkOverWorker, "run", run)
    sound = tmp_path / "a.wav"; sound.write_bytes(b"x")
    run_row = {"id": "run", "recording_id": "r", "segments_json": json.dumps(SEGS), "raw_segments_json": json.dumps(SEGS), "speaker_map_json": "{}",
               "model_name": "m", "device": "cpu", "metadata_json": "{}", "text_content": ""}
    ed = TranscriptEditor(run_row, backup_dir=str(tmp_path), name_db=db, audio_path=str(sound))
    ed.second_voices()
    end = time.time() + 10
    while getattr(ed, "_missed_win", None) is None and time.time() < end:
        qt.processEvents(); time.sleep(0.01)
    assert "3.8 GB" in asked[0] and db.recording_turns("r") == TURNS
    assert [h["text"] for h in ed._missed_win.heard] == ["I open the red door"]
    assert len(ed._read_rows()) == 2                                  # nothing is added by itself
    ed._add_missed([line])
    rows = ed._read_rows()
    assert [(r["text"], bool(r.get("speaker_confirmed"))) for r in rows][1] == ("I open the red door", False)
    ed._missed_win.close(); ed._dirty = False; ed.close()
