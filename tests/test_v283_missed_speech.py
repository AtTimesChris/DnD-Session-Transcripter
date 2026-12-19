"""v2.83 (C5): speech with no line: which stretches, what is offered, and adding them. Made-up lines."""
import json

import pytest

from app import missed_speech as ms
from test_v264_usability import _editor, app   # noqa: F401  (app is a fixture)


def line(i, a, b, text="hello there", sid="S1", reviewed=False):
    return {"_edit_id": f"e{i}", "start": a, "end": b, "speaker_id": sid, "text": text, "speaker_confirmed": reviewed, "words": []}


def turn(a, b, who="S1"):
    return {"start": a, "end": b, "speaker_id": who}


def clip(a, *words):
    return {"clip_start": round(max(0.0, a - ms.EDGE), 2), "clip_end": 0, "segments": [{"words": [{"word": " " + w, "start": s, "end": s + .2, "probability": .9} for w, s in words]}]}


LINES = [line(1, 0, 4, "We walk to the mill."), line(2, 10, 12, "Is anybody in here?"), line(3, 20, 22)]


def test_only_speech_with_no_line_over_it():
    turns = [turn(0.2, 3.8), turn(5, 5.4), turn(6, 6.5), turn(6.7, 7.4), turn(11, 13.5, "S2"), turn(14, 14.3), turn(15, 16.2, "S2"), turn(21.9, 24)]
    assert ms.spans(turns, LINES) == [(6.0, 7.4, "S1"), (15.0, 16.2, "S2"), (21.9, 24.0, "S1")]
    # two lines over each other cover their stretch once, and a list with numbers (older turns) is read too
    assert ms.spans([[0, 10, "S1"]], [line(1, 0, 1.5), line(2, 0, 1.5)]) == [(0.0, 10.0, "S1")]
    assert ms.spans([], LINES) == [] and ms.spans(turns, []) != []


def test_stretches_between_reviewed_lines_are_left_out():
    seen = [dict(LINES[0], speaker_confirmed=True), dict(LINES[1], speaker_confirmed=True), LINES[2]]
    assert ms.not_heard_yet([(6.0, 7.4, "S1"), (15.0, 16.2, "S2")], seen) == [(15.0, 16.2, "S2")]


def test_what_is_offered():
    found = [(6.0, 7.4, "S1"), (15.0, 16.2, "S2"), (24.0, 25.0, "S1"), (30.0, 34.0, "S1"), (40.0, 41.0, "S1")]
    clips = [clip(6.0, ("mill.", 5.6), ("Sixteen", 6.1), ("plus", 6.4), ("two.", 6.7), ("later", 7.9)),   # the edges belong to the lines beside it
             clip(15.0, ("Yeah.", 15.2)), clip(24.0, ("hello", 24.1), ("there", 24.4)),                    # the line beside it has these already... but it is 2 s away
             clip(30.0, *[(str(n), 30 + n * .3) for n in range(1, 12)])]
    heard = ms.heard_lines(found, clips, LINES + [line(4, 23, 23.9, "Oh, hello there!")])
    assert [(h["text"], h["little"], h["group"]) for h in heard] == [("Sixteen plus two.", False, "S1"), ("Yeah.", True, "S2")]
    assert heard[0]["start"] == 6.1 and heard[0]["end"] <= 7.4
    assert ms.still_missing(heard, LINES + [line(9, 6.0, 7.0)]) == heard[1:]


def test_whisper_noise_is_not_ticked():
    assert all(ms._LITTLE.match(t) for t in ("Thank you.", "Ha ha ha!", "Oh, okay.", "Mm-hmm.", "You")) and not ms._LITTLE.match("Yeah, the left door.")


class _DB:
    def __init__(self, turns):
        self.turns, self.meta = turns, {}

    def diarization_turns(self, _run):
        return self.turns

    def meta_get(self, k):
        return self.meta.get(k, "")

    def meta_set(self, k, v):
        self.meta[k] = v

    def __getattr__(self, name):   # anything else the editor asks for: nothing there
        if name.startswith("__"):
            raise AttributeError(name)
        raise AttributeError(name)


def test_adding_them_in_the_editor(app, tmp_path, monkeypatch):   # noqa: F811
    from PySide6.QtWidgets import QMessageBox
    from app.transcript_editor import TranscriptEditor
    ed = _editor(tmp_path, LINES, {"S1": {"role": "Player", "player": "Sam"}, "S2": {"role": "DM", "player": "Robin"}})
    real = ed.name_db
    try:
        audio = tmp_path / "a.wav"; audio.write_bytes(b"x"); ed.audio_path = str(audio)
        ed.name_db = _DB([turn(6, 7.4, "S2"), turn(15, 16.2, "S9")])
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
        asked = []

        def listen(self, title, clips, options, finished, followup=None):
            asked.append(clips)
            finished(json.dumps({"clips": [clip(6.0, ("Left", 6.1), ("door.", 6.5)), clip(15.0, ("I", 15.1), ("follow", 15.3), ("him.", 15.6))]}))
        monkeypatch.setattr(TranscriptEditor, "_listen_to", listen)
        ed.missed_speech()
        win = ed._missed_win
        assert len(asked) == 1 and len(win.heard) == 2
        win.table.item(1, 2).setText("I follow them.")
        win._add()
        now = ed._read_rows()
        assert [s["text"] for s in now if s["start"] in (6.1, 15.1)] == ["Left door.", "I follow them."]
        assert [(s["speaker_id"], s["speaker_confirmed"]) for s in now if s["start"] in (6.1, 15.1)] == [("S2", False), ("", False)]
        assert json.loads(ed.name_db.meta["missed_speech|probe"]) == [] and win.heard == []
        ed.undo(); assert len(ed._read_rows()) == 3
        win.close()
        ed.name_db.meta["missed_speech|probe"] = json.dumps([{"start": 6.1, "end": 6.7, "group": "S2", "text": "Left door.", "words": [], "little": False}])
        ed.missed_speech(); assert len(asked) == 1 and len(ed._missed_win.heard) == 1   # kept: not listened to again
        ed._missed_win.table.selectRow(0); ed._missed_win._drop()
        assert json.loads(ed.name_db.meta["missed_speech|probe"]) == []
    finally:
        ed.name_db = real
        ed._discard_unsaved = True; ed.reject()
