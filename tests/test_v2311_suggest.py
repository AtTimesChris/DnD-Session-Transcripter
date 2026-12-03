import wave

import numpy as np

from app import range_suggest as rs


def seg(a, b, text, words=None, reviewed=False):
    return {"start": a, "end": b, "text": text, "words": words or [], "speaker_confirmed": reviewed}


def write_wav(path, seconds, loud):
    """Quiet noise with a 300 Hz tone (speech level) on the given (start, end) stretches."""
    t = np.arange(int(seconds * 16000)) / 16000
    x = np.random.default_rng(1).normal(0, 30, len(t))
    for a, b in loud:
        m = (t >= a) & (t < b)
        x[m] += 8000 * np.sin(2 * np.pi * 300 * t[m])
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(16000)
        wf.writeframes(np.clip(x, -32768, 32767).astype("<i2").tobytes())


def test_repetition_needs_a_real_loop():
    assert not rs.is_repetitive("Yeah, yeah, yeah. I'm with you, boss.")
    assert rs.is_repetitive("Oh, yeah, yeah, yeah, yeah, yeah, yeah.")
    assert rs.is_repetitive("roll a ten roll a ten roll a ten roll a ten")
    assert not rs.is_repetitive("I'll roll it again. Roll a nine, roll a nine, roll a nine.")


def test_segment_flags_skip_reviewed_and_find_loops_low_conf_and_sparse():
    low = [{"word": w, "probability": 0.3} for w in ("a", "b", "c")]
    segs = [seg(0, 2, "yeah yeah yeah yeah yeah yeah"),
            seg(3, 4, "a b c", low),
            seg(5, 6, "a b c", low, reviewed=True),
            seg(10, 40, "long one"),
            seg(41, 51, "two words"),
            seg(52, 53, "Gleam."), seg(53, 54, "Gleam."), seg(54, 55, "gleam")]
    flags = rs.segment_flags(segs)
    reasons = [(a, r) for a, b, r, d in flags]
    assert (0, rs.REPEAT) in reasons and (3, rs.LOW_CONF) in reasons
    assert (5, rs.LOW_CONF) not in reasons
    assert (10, rs.LONG) in reasons and (41, rs.LONG) in reasons
    assert any(a == 52 and b == 55 and r == rs.REPEAT for a, b, r, d in flags)


def test_gaps_flagged_only_when_they_contain_speech_level_sound(tmp_path):
    wav = tmp_path / "a.wav"
    # speech in the segments, a silent 6 s gap (6-12) and a loud 6 s gap (16-22)
    write_wav(wav, 30, [(0, 6), (12, 16), (16.5, 21.5), (22, 30)])
    segs = [seg(0, 6, "talking here"), seg(12, 16, "more talking"), seg(22, 30, "and more")]
    flags = rs.gap_flags(segs, wav)
    assert [(a, b, r) for a, b, r, d in flags] == [(16, 22, rs.GAP)]


def test_without_audio_only_long_gaps_are_listed_unchecked():
    segs = [seg(0, 5, "a"), seg(11, 12, "b"), seg(30, 31, "c")]
    flags = rs.gap_flags(segs, None)
    assert [(a, b, r) for a, b, r, d in flags] == [(12, 30, rs.GAP_UNCHECKED)]


def test_merge_and_context():
    ranges = rs.merge_flags([(10, 12, rs.LOW_CONF, "x"), (13, 15, rs.GAP, "y"), (40, 41, rs.REPEAT, "z")])
    assert [(r["start"], r["end"], r["reasons"]) for r in ranges] == [(10, 15, [rs.LOW_CONF, rs.GAP]), (40, 41, [rs.REPEAT])]
    segs = [seg(9, 11, "one"), seg(11, 12, "two"), seg(20, 21, "far")]
    assert rs.context_text(segs, 10, 15) == "one / two"
    assert rs.context_text(segs, 13, 15).startswith("—")


def test_suggest_ranges_end_to_end(tmp_path):
    wav = tmp_path / "a.wav"
    write_wav(wav, 30, [(0, 6), (12, 16), (16.5, 21.5), (22, 30)])
    segs = [seg(0, 6, "talking here"), seg(12, 16, "more talking"), seg(22, 30, "and more talking that fills the whole eight seconds")]
    out = rs.suggest_ranges(segs, str(wav))
    assert len(out) == 1 and out[0]["start"] == 16 and out[0]["text"].startswith("—")
