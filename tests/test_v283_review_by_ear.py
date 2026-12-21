"""v2.83: the review keys on the line being heard, and Missed speech "Add and match voices". Made-up people and lines."""
import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import line_voice as lv, window_state
from app.database import Database
from app.review_by_ear import REACTION, Ear, line_at

PLAYING, PAUSED = QMediaPlayer.PlaybackState.PlayingState, QMediaPlayer.PlaybackState.PausedState
STOPPED = QMediaPlayer.PlaybackState.StoppedState


# ---- the rule, without a window ----
def _at(lines, t, **k):
    spans = sorted((a, b, n) for n, (a, b) in enumerate(lines))
    return line_at(spans, [x[0] for x in spans], t, **k)


def test_a_key_just_after_a_line_ended_belongs_to_that_line():
    lines = [(0, 3), (3, 4), (6, 9)]
    assert _at(lines, 2.9) == 0
    assert _at(lines, 3 + REACTION - 0.05) == 0 and _at(lines, 3 + REACTION + 0.05) == 1
    assert _at(lines, 5.8) == 1                       # silence: the line heard last
    assert _at(lines, 6.1) == 2                       # that one ended two seconds ago
    assert _at(lines, 0) == 0 and _at([(1, 2)], 0.5) is None


def test_lines_over_each_other():
    lines = [(0, 10), (4, 4.6)]                       # a short one said over a long one
    assert [_at(lines, t) for t in (3.9, 4.1, 4.7, 5.2)] == [0, 1, 1, 0]
    lines = [(0, 5), (3, 9)]                          # the second has been going for two seconds when the first ends
    assert [_at(lines, t) for t in (2.9, 3.1, 5.1)] == [0, 1, 1]


def test_a_line_that_was_not_played_gets_nothing():
    lines = [(0, 3), (3, 6)]
    assert _at(lines, 3.1, heard_from=3.0) == 1
    assert _at(lines, 3.1, heard_from=2.75) == 1      # a clip starts a quarter of a second early
    assert _at(lines, 3.1, heard_from=2.0) == 0


def _ear(lines):
    spans = [(a, b, n) for n, (a, b) in enumerate(lines)]; ear = Ear(); ear.resumed(0.0)
    return ear, lambda t, clock, **k: (ear.moved(spans, [x[0] for x in spans], t, clock, **k), ear.row)[1]


def test_playing_on_pausing_and_jumping():
    ear, at = _ear([(0, 3), (3, 6), (6, 9)])
    assert at(2.4, 0) == 0 and at(3.2, 0.4) == 0 and at(3.6, 0.8) == 1
    assert at(6.1, 3.3) == 1
    assert at(6.65, 3.9, playing=False) == 1          # paused: a late report of the player does not move it
    assert at(0.5, 4.0, playing=False) == 0           # the slider was put elsewhere
    ear.resumed(60.0)
    assert at(0.7, 60.2) == 0 and at(6.1, 60.3) == 2  # a jump: line 1 was not heard just now
    ear, at = _ear([(0, 3), (3, 6)])
    assert at(2.5, 0, speed=2.0) == 0 and at(3.9, 0.7, speed=2.0) == 0 and at(4.1, 0.8, speed=2.0) == 1   # half a second of your time


def test_play_shown_keeps_the_line_that_just_ended():
    ear, at = _ear([(0, 3), (3, 6), (50, 52)])
    at(2.9, 0); ear.clip_ended(0.1)
    assert at(50.0, 0.2) == 0 and at(50.2, 0.4) == 0 and at(50.5, 0.7) == 2


# ---- in the editor ----
class Player:
    """Stands in for QMediaPlayer: go(seconds) plays on to there."""

    def __init__(self, ed, monkeypatch):
        self.ed, self.pos, self.state, self.clock = ed, 0, STOPPED, 1000.0
        monkeypatch.setattr(time, "monotonic", lambda: self.clock)

    def _to(self, state):
        if state != self.state:
            self.state = state; self.ed._playback_state(state)

    def play(self): self._to(PLAYING)
    def pause(self): self._to(PAUSED)
    def stop(self): self._to(STOPPED); self.setPosition(0)
    def playbackState(self): return self.state
    def position(self): return self.pos
    def duration(self): return 100000
    def playbackRate(self): return 1.0
    def setPlaybackRate(self, _r): pass

    def setPosition(self, ms):
        if ms != self.pos: self.pos = ms; self.ed._playback_position(ms)

    def go(self, to):
        while self.state == PLAYING and self.pos < to * 1000 - 1:
            step = min(50, int(round(to * 1000)) - self.pos); self.clock += step / 1000; self.setPosition(self.pos + step)

    def __getattr__(self, _name):
        return lambda *a, **k: None


PEOPLE = {"SPEAKER_00": {"role": "DM", "player": "Robin"}, "SPEAKER_01": {"role": "Player", "player": "Sam"}}


@pytest.fixture
def make(tmp_path, monkeypatch):
    qt = QApplication.instance() or QApplication([]); made = []
    window_state.configure(tmp_path / "w.ini")

    def build(segs=None, on=True):
        from app.transcript_editor import TranscriptEditor
        segs = segs or [{"_edit_id": f"e{n}", "start": 2.0 * n, "end": 2.0 * n + 2, "text": f"Line {n}", "speaker_id": "SPEAKER_00"} for n in range(12)]
        run = {"id": "run", "recording_id": "rec", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs), "speaker_map_json": json.dumps(PEOPLE),
               "model_name": "m", "device": "cpu", "metadata_json": "{}", "text_content": ""}
        ed = TranscriptEditor(run, backup_dir=str(tmp_path), name_db=Database(str(tmp_path / "t.sqlite3")))
        ed.said = []; ed._notify = lambda t, *a, **k: ed.said.append(t)
        ed.player = Player(ed, monkeypatch)
        if on is not None: ed.ear_box.setChecked(on)
        ed.show(); ed.activateWindow(); qt.processEvents(); made.append(ed)
        ed.table.setFocus(); ed.table.setCurrentCell(0, 3); qt.processEvents()
        return ed
    yield build
    for ed in made:
        ed._discard_unsaved = True; ed.reject()
    window_state._settings = None


def _key(ed, key, mod=Qt.AltModifier):
    QTest.keyClick(ed, key, mod); QApplication.processEvents()


def _state(ed):
    return {s["_edit_id"]: (s["speaker_id"][-1:], s["speaker_confirmed"]) for s in ed._read_rows() if s["speaker_confirmed"]}


def _head(ed, r):
    it = ed.table.verticalHeaderItem(r); return it.text() if it else ""


def test_off_until_switched_on_and_remembered(make):
    ed = make(on=None)
    assert not ed.ear_box.isChecked()
    ed.play_from_selected(); ed.player.go(5); _key(ed, Qt.Key_1)
    assert _state(ed) == {"e0": ("1", True)} and "⌨" not in "".join(_head(ed, r) for r in range(12)) and _head(ed, 2).endswith("▶")
    ed.ear_box.setChecked(True)
    assert make(on=None).ear_box.isChecked()


def test_keys_hit_the_line_heard_and_each_is_one_undo(make):
    ed = make()
    ed.play_from_selected(); ed.player.go(5.0)                     # line 2 is heard, line 0 was clicked
    assert _head(ed, 2).endswith("⌨") and ed.ear_box.text().endswith("line 3")
    _key(ed, Qt.Key_1)
    ed.player.go(6.3)                                             # 0.3 s into line 3: still for line 2
    assert ed._key_row() == 2
    ed.player.go(7.0); _key(ed, Qt.Key_Return, Qt.ControlModifier)  # line 3: ticked, no jump
    ed.player.go(8.2); _key(ed, Qt.Key_1)                         # just after line 3 ended
    assert _state(ed) == {"e2": ("1", True), "e3": ("1", True)} and ed.player.state == PLAYING
    _key(ed, Qt.Key_Z, Qt.ControlModifier); assert _state(ed) == {"e2": ("1", True), "e3": ("0", True)}
    _key(ed, Qt.Key_Z, Qt.ControlModifier); assert _state(ed) == {"e2": ("1", True)}
    _key(ed, Qt.Key_Z, Qt.ControlModifier); assert _state(ed) == {}
    ed.player.go(9.0); assert _head(ed, 4).endswith("⌨") and sum("⌨" in _head(ed, r) for r in range(12)) == 1


def test_paused_the_line_paused_on_until_another_is_chosen(make):
    ed = make()
    ed.play_from_selected(); ed.player.go(5.0); ed.toggle_play_segment(); assert ed.player.state == PAUSED
    _key(ed, Qt.Key_1); assert _state(ed) == {"e2": ("1", True)}
    ed.toggle_play_segment(); assert ed.player.state == PLAYING and ed.player.pos == 5000   # goes on, not back to the clicked line
    ed.player.go(7.0); ed.player.pause()
    _key(ed, Qt.Key_Return, Qt.ControlModifier)                   # ticks line 3 and goes to line 4, as without sound
    _key(ed, Qt.Key_Return, Qt.ControlModifier)
    assert set(_state(ed)) == {"e2", "e3", "e4"}
    ed.table.setCurrentCell(9, 3); assert _head(ed, 9).endswith("⌨")
    _key(ed, Qt.Key_1); assert _state(ed)["e9"] == ("1", True)


def test_one_segment_stopped_at_its_end(make):
    ed = make(); ed.table.setCurrentCell(4, 3)
    ed.play_selected_segment(); ed.player.go(99)
    assert ed.player.state == PAUSED and ed._key_row() == 4
    ed.table.setCurrentCell(5, 3); ed.play_selected_segment(); ed.player.go(10.1)
    assert ed._key_row() == 5                                     # started on purpose: not the line before


def test_typing_keeps_its_line(make):
    ed = make(); box = ed._cw(1, 3)
    ed.play_from_selected(); ed.table.setCurrentCell(1, 3); box.setFocus(); QApplication.processEvents()
    if QApplication.focusWidget() is not box: pytest.skip("no keyboard focus off screen")
    ed.player.go(3.0); assert ed._key_row() == 1
    ed.player.go(5.0); assert ed._key_row() == 2                  # the program put the cursor there: not typing
    QTest.keyClicks(box, "x"); ed.player.go(9.0)
    assert ed._key_row() == 1 and _head(ed, 1).endswith("⌨")
    QTest.keyClick(box, Qt.Key_1, Qt.AltModifier)
    assert _state(ed) == {"e1": ("1", True)}
    ed.table.setFocus(); QApplication.processEvents()
    assert ed._key_row() == 4 and _head(ed, 4).endswith("⌨")


def test_a_line_the_filter_hides_is_left_alone(make):
    ed = make(); ed.play_from_selected(); ed.player.go(5.0); ed.table.setRowHidden(2, True)
    _key(ed, Qt.Key_1); assert _state(ed) == {} and "not in what Show lists" in ed.said[-1]


def test_the_likeliest_two_are_of_the_line_heard(make):
    ed = make(); ed._voice_cache = None; ed.name_db.meta_set("voice_match|run", json.dumps({"e2": ["Sam", 0.5]})); ed.name_db.meta_set("voice_second|run", json.dumps({"e2": ["Robin", 0.4]}))
    ed.play_from_selected(); ed.player.go(1.0); assert ed.voice_guess_btns[0].isHidden()
    ed.player.go(5.0); assert ed.voice_guess_btns[0].text() == "Alt+Q: Sam 50%"
    _key(ed, Qt.Key_Q); assert _state(ed) == {"e2": ("1", True)}


# ---- Add and match voices ----
def _voice(n, wobble=0.0):
    v = np.zeros(8, dtype="float32"); v[n] = 1; v[7] = wobble; return v


HEARD = [{"start": 40.0, "end": 41.0, "group": "SPEAKER_00", "text": "The left door.", "words": [], "little": False},
         {"start": 45.0, "end": 46.0, "group": "", "text": "I follow them.", "words": [], "little": False},
         {"start": 50.0, "end": 51.0, "group": "", "text": "Mm-hmm.", "words": [], "little": True}]


def _reviewed(n=12):
    return [{"_edit_id": f"e{i}", "start": 2.0 * i, "end": 2.0 * i + 1, "text": f"Line {i}", "speaker_id": f"SPEAKER_0{i % 2}", "speaker_confirmed": i < n} for i in range(14)]


@pytest.fixture
def match(make, monkeypatch, tmp_path):
    """(editor, window, finish): the worker does not listen; finish() hands over what recognise() makes of made-up voices."""
    from app.transcript_editor import TranscriptEditor
    asked = []
    monkeypatch.setattr(TranscriptEditor, "_start_voices", lambda self, title, lines, learned, done, failed: asked.append((lines, learned, done, failed)))

    def go(segs):
        ed = make(segs, on=False); audio = tmp_path / "a.wav"; audio.write_bytes(b"x"); ed.audio_path = str(audio)
        ed.name_db.meta_set("voice_match|run", json.dumps({"e12": ["Sam", 0.6]}))
        ed.name_db.meta_set("missed_speech|run", json.dumps(HEARD))
        win = ed._show_missed(HEARD); win._add(win.add_match)

        def finish():
            lines, learned, done, _failed = asked[-1]
            vectors = {k: _voice(int(who == "Sam"), n / 20) for n, (k, who) in enumerate(learned["own"])}
            vectors.update({k: _voice(1) for k in lines.values()})      # both new lines sound like Sam
            done({"found": lv.recognise(vectors, learned["own"], [], lines), "new": {}, "overlaps": None, "seconds": 1})
        return ed, asked, finish
    return go


def _new(ed):
    return [(s["text"], s["speaker_id"], s["speaker_confirmed"]) for s in ed._read_rows() if s["start"] >= 40]


def test_new_lines_get_their_voice_in_one_undo_step(match):
    ed, asked, finish = match(_reviewed()); before = ed._undo_state
    assert len(asked) == 1 and len(asked[0][0]) == 2                  # only the two ticked lines are listened to
    assert _new(ed) == [("The left door.", "SPEAKER_00", False), ("I follow them.", "", False)]
    old = [s for s in ed._read_rows() if s["start"] < 40]
    finish()
    assert _new(ed) == [("The left door.", "SPEAKER_01", False), ("I follow them.", "SPEAKER_01", False)]
    assert [s for s in ed._read_rows() if s["start"] < 40] == old
    assert "e12" in ed._voice_found() and len(ed._voice_found()) == 3    # beside what was found before
    ed.undo(); assert _new(ed) == [] and len(ed._read_rows()) == 14 and not ed._undo_stack
    ed.redo(); assert [x[1] for x in _new(ed)] == ["SPEAKER_01"] * 2
    assert before is not None


def test_what_was_done_meanwhile_stays(match):
    ed, _asked, finish = match(_reviewed())
    row = next(r for r in range(ed.table.rowCount()) if ed._row_segment(r)["start"] == 40)
    ed._cw(row, 4).setChecked(True); ed._undo_capture()               # Reviewed by hand while it listens
    finish()
    assert _new(ed) == [("The left door.", "SPEAKER_00", True), ("I follow them.", "SPEAKER_01", False)]
    ed.undo(); assert [x[2] for x in _new(ed)] == [False, False]
    ed.undo(); assert _new(ed) == []


def test_undone_while_it_listens(match):
    ed, _asked, finish = match(_reviewed()); ed.undo(); finish()
    assert _new(ed) == [] and "not in the transcript any more" in ed.said[-1]


def test_without_voices_the_lines_are_only_added(match):
    ed, asked, _finish = match(_reviewed(4))
    assert asked == [] and len(_new(ed)) == 2 and "no voices to compare with yet" in ed.said[-1]


def test_stopped_or_failed_the_lines_are_there(match):
    ed, asked, _finish = match(_reviewed()); asked[0][3]("RuntimeError: Stopped.")
    assert len(_new(ed)) == 2 and "you stopped it" in ed.said[-1]


def test_reviewed_lines_are_never_given_a_speaker():
    segs = [{"_edit_id": "a", "speaker_id": "S0", "speaker_confirmed": True}, {"_edit_id": "b", "speaker_id": "S1"}, {"_edit_id": "c", "speaker_id": "S0"}]
    out, got = lv.given(segs, {"a": "S0", "b": "S0", "c": "S0"}, {"a": "S2", "b": "S2", "c": "S2"})
    assert got == ["c"] and [s["speaker_id"] for s in out] == ["S0", "S1", "S2"] and segs[2]["speaker_id"] == "S0"
