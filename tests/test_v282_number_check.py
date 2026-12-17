"""v2.82 (C1): Listen again for numbers. Made-up lines."""
import json

import pytest

from app import number_check as nc
from test_v273_fixes import DM, _dialog, app, seg   # noqa: F401  (app is a fixture)


def clip(a, b, *words):
    return {"clip_start": a, "clip_end": b, "segments": [{"start": a, "end": b, "text": "", "words": [
        {"start": t, "end": t + 0.4, "word": w, "probability": 0.9} for t, w in words]}]}


def test_pieces_cover_roll_talk_and_leave_out_reviewed_stretches():
    segs = [seg(100, DM, "Roll perception."), seg(300, "s1", "Lovely weather."), seg(500, DM, "Roll a save.")]
    segs[2]["speaker_confirmed"] = True
    parts = nc.pieces(segs)
    assert parts[0][0] == 97.0 and all(b - a <= nc.PIECE for a, b in parts)
    assert not any(a < 305 and b > 295 for a, b in parts)            # no roll talk there
    assert not any(a <= 500 and b >= 502 for a, b in parts)          # the Reviewed line's own piece
    assert nc.pieces([seg(300, "s1", "Lovely weather.")]) == []


def test_only_numbers_the_transcript_does_not_have_are_kept():
    segs = [seg(100, DM, "Roll perception."), seg(103, "s1", "Not plenty."), seg(106, "s2", "Fifteen.")]
    parts = [(97.0, 104.0), (104.0, 111.0)]
    clips = [clip(95.5, 105.5, (103.2, " Nat"), (103.6, " 20."), (104.9, " 18")),      # 104.9 is the next piece's
             clip(102.5, 112.5, (103.6, " 20."), (106.2, " 15."), (107.0, " 2"), (108.0, " 108"))]
    assert nc.new_numbers(parts, clips, segs) == [{"t": 103.8, "n": 20, "again": False}]


def test_heard_twice_is_marked_and_ranked_first():
    found = [{"t": 50.0, "n": 17, "again": False}, {"t": 103.8, "n": 20, "again": False}]
    second = [clip(99.8, 107.8, (103.5, "twenty")), clip(48.0, 52.0, (50.0, "seven"))]
    marked = nc.mark_again(found, second)
    assert [f["again"] for f in marked] == [False, True]
    rows = nc.candidates(marked, [seg(49, "s1", "So anyway."), seg(103, "s1", "Not plenty.")])
    assert [(c["number"], c["edit_id"], c["why"]) for c in rows] == [
        (20, "e103", "heard when listening again, twice"), (17, "e49", "heard when listening again, once")]


def test_a_number_dealt_with_is_not_offered_again():
    found = [{"t": 103.8, "n": 20, "again": True}]
    segs = [seg(103, "s1", "Not plenty.")]
    key = nc.candidates(found, segs)[0]["key"]
    assert nc.candidates(found, segs, dismissed={key}) == []
    assert nc.candidates(found, segs, rolls=[(103.3, 20)]) == []                      # added as a roll
    assert nc.candidates(found, [seg(103, "s1", "Nat 20.")]) == []                    # the line was corrected
    assert nc.candidates(found, []) == [] and nc.candidates([], segs) == []


def test_the_possible_rolls_window_offers_them_and_the_button(app):   # noqa: F811
    import app.roll_finder_dialog as rfd
    segs = [seg(10, DM, "Give me a perception check."), seg(14, "s1", "Fourteen."), seg(60, "s1", "Not plenty.")]
    d = _dialog(segs, {})
    win = rfd.PossibleRollsDialog(d)
    assert win.listen_btn.isHidden() and not any(c.get("heard") for c in win.items)   # an editor without it: no button
    win.close()
    asked = []
    d.ctx.heard_numbers = lambda: [{"t": 61.0, "n": 20, "again": True}]
    d.ctx.listen_numbers = asked.append
    win = rfd.PossibleRollsDialog(d)
    assert not win.listen_btn.isHidden() and [c["number"] for c in win.items if c.get("heard")] == [20]
    win.listen_btn.click()
    assert asked == [win.refill]
    win.close(); d.close()


class _Word:
    def __init__(self, t, w):
        self.start, self.end, self.word, self.probability = t, t + 0.3, w, 0.9


class _Seg:
    def __init__(self, t, w):
        self.start, self.end, self.text, self.words = t, t + 0.5, w, [_Word(t, w)]


@pytest.mark.parametrize("follow", [False, True])
def test_the_worker_runs_the_second_listen_with_the_same_model(monkeypatch, follow):
    import sys
    import types
    import numpy as np
    import app.range_transcribe as rt
    runs, loads = [], []

    class Model:
        def __init__(self, *a, **k):
            loads.append(a)

        def transcribe(self, samples, hotwords=None, **options):
            runs.append((hotwords, options.get("beam_size")))
            return iter([_Seg(1.0, " 20")]), None

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    monkeypatch.setattr(rt, "normalise_audio", lambda *a: "x.wav")
    monkeypatch.setattr(rt, "read_clip", lambda wav, a, b: (np.zeros(int((b - a) * 16000), dtype="float32"), a))
    w = rt.RangeTranscriptionWorker("r", "a", "out", 0, 10, device="cpu", clips=[(0, 10), (20, 30)], options=nc.LISTEN,
                                    followup=(lambda clips: ([(5, 9)], nc.AGAIN)) if follow else None)
    got, failed = [], []
    w.finished.connect(got.append); w.failed.connect(failed.append)
    w.run()
    assert not failed
    data = json.loads(got[0])
    assert len(loads) == 1 and [c["clip_start"] for c in data["clips"]] == [0, 20]
    assert data["clips"][1]["segments"][0]["start"] == 21.0
    assert runs[:2] == [(nc.HINT, 5)] * 2
    if follow:
        assert runs[2:] == [(None, 10)] and data["clips2"][0]["segments"][0]["words"][0]["start"] == 6.0
    else:
        assert len(runs) == 2 and "clips2" not in data
