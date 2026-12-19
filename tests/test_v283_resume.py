"""v2.83 (N151): a transcription that was cut off goes on where it stopped. Made-up lines; the model is a stand-in."""
import json
import sys
import types
import wave
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import pytest

from app import transcription_resume as tr
from test_v266_main_window import app, window, _session   # noqa: F401  (fixtures)

NOW = datetime(2026, 5, 2, 12, 0, tzinfo=timezone.utc)
SIGN = tr.signature("large", "cuda", "float16", "en", .4, True, "names", "", "lift")


def lines(n, step=10.0):
    return [{"start": i * step, "end": i * step + 9, "text": f"line {i}", "words": [], "speaker_id": ""} for i in range(n)]


def checkpoint(folder, name="r1_large_1", state="RUNNING", n=30, sign=SIGN, when=NOW):
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{name}.checkpoint.json"
    p.write_text(json.dumps({"recording_id": "r1", "state": state, "updated_at": when.isoformat(), "segments": lines(n), "metadata": {"signature": sign}}), encoding="utf-8")
    return p


def test_which_checkpoint_is_carried_on(tmp_path):
    find = lambda **k: tr.find(tmp_path, "r1", SIGN, now=NOW + timedelta(hours=1), **k)
    assert find() is None and tr.find(tmp_path / "none", "r1", SIGN) is None
    good = checkpoint(tmp_path)
    checkpoint(tmp_path, "r1_large_2", state="STOPPED", when=NOW + timedelta(minutes=5)); checkpoint(tmp_path, "r1_large_3", state="COMPLETE", when=NOW + timedelta(minutes=6))
    checkpoint(tmp_path, "r1_large_4", sign="other", when=NOW + timedelta(minutes=7)); checkpoint(tmp_path, "r1_large_5", n=5, when=NOW + timedelta(minutes=8))
    checkpoint(tmp_path, "r2_large_6", when=NOW + timedelta(minutes=9)); (tmp_path / "r1_x.checkpoint.json").write_text("{half", encoding="utf-8")
    assert find() == good
    newer = checkpoint(tmp_path, "r1_large_7", state="INTERRUPTED", when=NOW + timedelta(minutes=10))
    assert find() == newer and find(used={newer.name}) == good
    assert find(after=(NOW + timedelta(minutes=1)).isoformat(), used={newer.name}) is None   # a version was saved since
    assert tr.find(tmp_path, "r1", SIGN, now=NOW + timedelta(days=9)) is None


def test_the_last_line_is_done_again(tmp_path):
    got, at = tr.load(checkpoint(tmp_path, n=3))
    assert [s["text"] for s in got] == ["line 0", "line 1"] and at == 19
    assert tr.kept([]) == ([], 0.0) and tr.kept(lines(1)) == ([], 0.0) and tr.load(tmp_path / "no.json") == ([], 0.0)


@pytest.fixture
def whisper(monkeypatch):
    heard = []

    class Model:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, sound, **options):
            heard.append(sound)
            return iter([NS(start=1.0, end=3.0, text=" the rest", words=[NS(start=1.0, end=2.0, word=" the", probability=.9)])]), NS(language="en")
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    return heard


def _run(tmp_path, monkeypatch, resume=""):
    from app import transcription as t
    wav = tmp_path / "a.wav"
    with wave.open(str(wav), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\1\0" * 16000 * 400)
    monkeypatch.setattr(t, "normalise_audio", lambda src, dst, emit=None: str(wav))
    w = t.TranscriptionWorker("r1", str(wav), "large", "cpu", "int8", output_root=str(tmp_path), resume=resume, signature=SIGN)
    out, bad = [], []
    w.finished.connect(lambda *a: out.append(a)); w.failed.connect(lambda *a: bad.append(a)); w.run()
    assert not bad, bad
    data, meta = out[0][5].split("\n__METADATA__\n")
    return json.loads(data), json.loads(meta)


def test_the_rest_is_transcribed_and_its_times_moved(tmp_path, monkeypatch, whisper, app):   # noqa: F811
    cut = checkpoint(tmp_path, n=31)   # the last whole line ends at 299 s
    data, meta = _run(tmp_path, monkeypatch, str(cut))
    assert len(whisper[0]) == (400 - 299) * 16000
    assert len(data["segments"]) == 31 and data["segments"][-1]["start"] == 300.0 and data["segments"][-1]["words"][0]["end"] == 301.0
    assert data["text"].splitlines()[-2:] == ["line 29", "the rest"] and meta["resumed_at_seconds"] == 299 and meta["completion_status"] == "COMPLETE"
    kept = json.loads(open(meta["checkpoint_file"], encoding="utf-8").read())
    assert kept["metadata"].get("resumed_lines") == 30 and len(kept["segments"]) == 31


def test_without_one_everything_is_done(tmp_path, monkeypatch, whisper, app):   # noqa: F811
    for resume in ("", str(tmp_path / "gone.json")):
        data, meta = _run(tmp_path, monkeypatch, resume)
        assert isinstance(whisper[-1], str) and len(data["segments"]) == 1 and data["segments"][0]["start"] == 1.0 and "resumed_from_checkpoint" not in meta


def test_the_main_window_finds_it(window, app):   # noqa: F811
    w, db, tmp = window
    w.config["recordings_dir"] = str(tmp / "rec"); rid, _run_id = _session(w, db, tmp)
    cfg = dict(w.config, whisper_language="en"); ask = lambda: w._cut_off_run(rid, "large", "cuda", "float16", "", "", cfg)
    path, sign = ask(); assert path == "" and sign
    soon = datetime.now(timezone.utc) + timedelta(minutes=1)
    p = checkpoint(tmp / "rec" / "Transcripts" / ".checkpoints", f"{rid}_large_1", sign=sign, when=soon)
    assert ask()[0] == str(p)
    db.save_transcript(rid, "en", "large", "x", "[]", "cuda", "float16", json.dumps({"resumed_from_checkpoint": str(p)}))
    assert ask()[0] == ""
