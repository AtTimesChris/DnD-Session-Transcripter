"""v2.66: session titles, played-on dates, the progress shares, the voiceprint fingerprint and the Whisper language of a
re-transcribe. Qt-free. Made-up names only."""
import numpy as np

from app.range_transcribe import ALTERNATIVES, RangeTranscriptionWorker, run_language, whisper_options
from app.session_list import (default_title, format_day, gap_counts, gaps_progress, parse_day, review_signature,
                              rolls_progress, share, shown_title, speakers_progress)


def test_default_title_from_the_file_name():
    assert default_title("DnD Probe Night 06 - Trimmed copy.m4a") == "Probe Night 06"
    assert default_title("DnD Probe Night 3 Full.mp3") == "Probe Night 3"
    assert default_title("D&D_Probe_Night_4.wav") == "Probe Night 4"
    assert default_title("Session 2.wav") == "Session 2"
    assert default_title("Fuller Tales 1.wav") == "Fuller Tales 1"          # "Full" only as a word of its own
    assert default_title("Full.wav") == "Full"                              # nothing left: the plain name
    assert shown_title("  My title ", "DnD x.wav") == "My title" and shown_title("", "DnD Probe 5.wav") == "Probe 5"


def test_dates_read_and_shown():
    assert format_day("2026-10-31") == "31 Oct 2026"
    assert format_day("2026-10-31T14:05:00+00:00") == "31 Oct 2026"
    assert format_day("") == "" and format_day("not a date") == ""
    assert parse_day("31 Oct 2026") == "2026-10-31" == parse_day("31/10/2026") == parse_day("31 October 2026")
    assert parse_day("") is None


def test_progress_shares():
    assert share(1, 3) == 33 and share(0, 0) is None and share(5, 4) == 100
    assert speakers_progress(None)[0] is None
    pct, text, tip = speakers_progress({"segments": 4, "reviewed": 1, "has_speakers": True})
    assert (pct, text) == (25, "1/4")
    assert gaps_progress(None)[1] == "not opened" and gaps_progress('{"checked": 3, "total": 4}')[:2] == (75, "3/4")
    assert gaps_progress('{"checked": 0, "total": 0}')[:2] == (100, "no gaps")
    assert rolls_progress(None)[:2] == (None, "not opened")
    assert rolls_progress('{"pct": 42, "done": 5, "rows": 9}')[:2] == (42, "42%")
    assert rolls_progress("broken json")[1] == "not opened"


def test_gap_counts_keep_gaps_dealt_with():
    ranges = [{"start": 10.0, "end": 20.0, "reasons": ["Gap with sound"]},
              {"start": 30.0, "end": 40.0, "reasons": ["Gap with sound", "Low confidence"]},
              {"start": 50.0, "end": 55.0, "reasons": ["Repeated text"]}]
    assert gap_counts(ranges, []) == (0, 2)
    assert gap_counts(ranges, [(10.0, 20.0, True)]) == (1, 2)
    assert gap_counts(ranges, [(50.0, 55.0, False)]) == (0, 2)              # not a gap: not counted
    assert gap_counts(ranges, [(10.0, 20.0, True), (70.0, 80.0, True)]) == (2, 3)   # filled since: still checked


def test_review_signature_changes_only_with_reviewed_lines_or_mapping():
    segs = [{"start": 1.0, "end": 2.0, "speaker_id": "S1", "speaker_confirmed": True, "text": "Hello"},
            {"start": 3.0, "end": 4.0, "speaker_id": "S2", "speaker_confirmed": False, "text": "There"}]
    smap = {"S1": {"player": "Pat"}}
    base = review_signature(segs, smap)
    edited = [dict(segs[0], text="Hello there"), segs[1]]
    assert review_signature(edited, smap) == base                          # text edits do not matter
    assert review_signature([segs[0], dict(segs[1], speaker_confirmed=True)], smap) != base
    assert review_signature(segs, {"S1": {"player": "Robin"}}) != base
    assert review_signature(segs, dict(smap, _note="x")) == base           # "_" keys are not mapping


# ---- bug A: re-transcribe passes the transcript's language ------------------------------------------------------------

def test_run_language_and_options():
    assert run_language("en") == "en" and run_language("DE") == "de"
    assert run_language("") == "en" and run_language(None) == "en" and run_language("english language") == "en"
    assert whisper_options(0.4, 5, True, True)["language"] == "en"
    assert whisper_options(0.4, 5, True, True, "fr")["language"] == "fr"


class _FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return [], None


def test_variants_and_short_pieces_pass_the_language():
    w = RangeTranscriptionWorker("rec", "x.wav", ".", 0, 4, variants=ALTERNATIVES, language="")
    assert w.language == "en"
    got = []
    w.finished.connect(got.append)
    model = _FakeModel()
    samples = np.zeros(16000 * 4, dtype=np.float32)
    w._run_variants(model, (samples, 0.0, 0.0, 4.0), True, 0.0)
    assert got and len(model.calls) > len(ALTERNATIVES) - 1                # D runs several short pieces
    assert all(call.get("language") == "en" for call in model.calls)
    w2 = RangeTranscriptionWorker("rec", "x.wav", ".", 0, 4, language="nl")
    assert w2.language == "nl"
