"""v2.83 (N157): the check of a new recording. Made-up sound."""
import math
import struct
import wave

import pytest

from app import recording_health as rh
from app.media import ffmpeg_executable
from test_v266_main_window import app, window   # noqa: F401  (fixtures)

EXE = ffmpeg_executable()
needs_ffmpeg = pytest.mark.skipif(not EXE, reason="FFmpeg is not there")


def sound(path, left, right=None, seconds=3, top=32767):
    """A tone; left / right: loudness 0 to 1 (over 1 is cut off at the top)."""
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1 if right is None else 2); f.setsampwidth(2); f.setframerate(8000)
        frames = bytearray()
        for i in range(8000 * seconds):
            for level in ([left] if right is None else [left, right]):
                frames += struct.pack("<h", max(-top, min(top, int(level * top * math.sin(i * .3)))))
        f.writeframes(bytes(frames))
    return path


@needs_ffmpeg
def test_fit_silent_quiet_and_one_sided(tmp_path):
    look = lambda *a, **k: rh.faults(rh.measure(sound(tmp_path / "a.wav", *a, **k), EXE))
    assert look(.2) == [] and look(.2, .1) == []
    assert "no sound" in look(0.0)[0] and "very quiet" in look(.005)[0]
    assert "cut off at the top" in " ".join(rh.faults({"seconds": 999, "samples": rh.measure(sound(tmp_path / "loud.wav", 3.0), EXE)["samples"] * 4}))
    assert look(.2, 0.0) == ["its right channel is silent: only one side was recorded (it can be transcribed)"]


@needs_ffmpeg
def test_a_damaged_file(tmp_path):
    bad = tmp_path / "b.m4a"; bad.write_bytes(b"not a recording")
    assert "cannot be read" in rh.faults(rh.measure(bad, EXE))[0]


def test_faults_from_the_figures():
    ok = [{"rms": -25.0, "peak": -1.0, "clipped": 0.0}]
    loud = [{"rms": -8.0, "peak": 0.0, "clipped": 0.01}]
    assert rh.faults({"seconds": 9000, "samples": [ok] * 6}) == []
    assert "cut off at the top" in rh.faults({"seconds": 9000, "samples": [loud] * 4 + [ok] * 2})[0]
    assert rh.faults({"seconds": 9000, "samples": [loud] + [ok] * 5}) == []   # one shout is no fault
    assert "2 of 6 places" in rh.faults({"seconds": 9000, "samples": [ok] * 4 + [None] * 2})[0]


@needs_ffmpeg
def test_importing_says_so(window, app, monkeypatch):   # noqa: F811
    w, db, tmp = window
    said = []
    monkeypatch.setattr(w, "_notify", said.append)
    w._import_paths([str(sound(tmp / "fine.wav", .2))]); assert len(said) == 1
    w._import_paths([str(sound(tmp / "silent.wav", 0.0))])
    assert "silent.wav" in said[-1] and "no sound" in said[-1] and len(db.recordings(w.current_campaign_id)) == 2   # said, not refused
