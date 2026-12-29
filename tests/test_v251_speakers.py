"""v2.51: faster speaker fixing. Alt+0 … Alt+9 set a line's speaker, a filter for short unreviewed lines, a filter
for Reviewed lines whose words are still Whisper's, initials in {name} markup, and the short-line rule measurement."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

import app.transcript_editor as te
from app.compare_logic import heard_words_index, words_as_heard
from app.markup_split import AMBIGUOUS, initials_lookup, parse_markup, resolve_with_codes
from app.speaker_eval import score


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


MAP = {"SPEAKER_00": {"role": "DM", "player": "Pat", "character": ""},
       "SPEAKER_01": {"role": "Player", "player": "Jo", "character": "Brindle Ashfoot"},
       "SPEAKER_02": {"role": "Player", "player": "Jem", "character": "Kestrel", "player_nicknames": "Jemmy"},
       "SPEAKER_03": {"role": "Player", "player": "Sam", "character": "Ash"}}


def _editor(tmp_path, n=120):
    segs = []
    for i in range(n):
        length = 1.0 if i % 2 else 3.0                 # every other line is short
        words = [{"start": i * 4.0 + k * 0.2, "end": i * 4.0 + k * 0.2 + 0.15, "word": f" w{i}x{k}"} for k in range(3)]
        segs.append({"start": i * 4.0, "end": i * 4.0 + length, "text": " ".join(w["word"].strip() for w in words),
                     "speaker_id": f"SPEAKER_0{i % 3}", "speaker_confirmed": i % 4 == 0, "words": words})
    raw = [dict(s) for s in segs]
    segs[4]["text"] = "Corrected by hand"             # a Reviewed line whose words were changed
    segs[8]["text"] = segs[8]["text"].upper() + "!"   # punctuation / capitals only: still as heard
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(raw),
           "speaker_map_json": json.dumps(MAP), "metadata_json": "{}", "model_name": "test", "device": "cpu",
           "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path)); ed.resize(1200, 800); ed.show()
    QApplication.processEvents()
    return ed


def _close(ed):
    ed._discard_unsaved = True; ed.reject()


def test_alt_number_sets_the_speaker_ticks_reviewed_and_stays(app, tmp_path):
    ed = _editor(tmp_path)
    notes = []
    ed._notify = notes.append
    try:
        row = 101                                       # far down: still staged, not built
        assert ed._staged_segment(row) is not None
        ed.table.setCurrentCell(row, 3)
        ed.set_speaker_by_number(3)
        seg = ed._row_segment(row)
        assert seg["speaker_id"] == "SPEAKER_03" and seg["speaker_confirmed"] and ed.table.currentRow() == row
        assert "Speaker 03" in notes[-1] and "Reviewed" in notes[-1]
        ed.undo()
        seg = ed._row_segment(row)
        assert seg["speaker_id"] == "SPEAKER_02" and not seg["speaker_confirmed"]
    finally:
        _close(ed)


def test_alt_number_for_a_missing_speaker_or_the_same_one(app, tmp_path):
    ed = _editor(tmp_path)
    notes = []
    ed._notify = notes.append
    try:
        ed.table.setCurrentCell(5, 3)
        before = ed._row_segment(5)
        ed.set_speaker_by_number(7)
        assert ed._row_segment(5) == before and "no Speaker 07" in notes[-1]
        ed.set_speaker_by_number(2)                     # line 5 is already Speaker 02: only Reviewed is ticked
        seg = ed._row_segment(5)
        assert seg["speaker_id"] == "SPEAKER_02" and seg["speaker_confirmed"]
        assert [n for n, _sid in ed._numbered_speakers()] == [0, 1, 2, 3]
    finally:
        _close(ed)


def test_short_lines_filter_and_ctrl_j(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("short"))
        shown = [r for r in range(ed.table.rowCount()) if not ed.table.isRowHidden(r)]
        assert shown and all(r % 2 == 1 for r in shown)          # short lines only, none Reviewed (those are even)
        ed.table.setCurrentCell(shown[0], 3); ed.jump_unreviewed()
        assert ed.table.currentRow() == shown[1]
        # the speaker entries after the fixed filters are still rebuilt in the right place
        ed._refresh_filter_speakers()
        assert ed.speaker_filter.itemData(ed._fixed_filters) == "SPEAKER_00"
        assert ed.speaker_filter.findData("talk:chat") == ed._fixed_filters - 2   # v2.100: then the heading "One speaker"
    finally:
        _close(ed)


def test_words_as_heard_filter(app, tmp_path):
    ed = _editor(tmp_path)
    try:
        ed.speaker_filter.setCurrentIndex(ed.speaker_filter.findData("heard"))
        shown = {r for r in range(ed.table.rowCount()) if not ed.table.isRowHidden(r)}
        reviewed = {r for r in range(ed.table.rowCount()) if r % 4 == 0}
        assert 4 not in shown and 8 in shown and shown == reviewed - {4}
    finally:
        _close(ed)


def test_words_as_heard_rules():
    raw = [{"start": 0, "end": 3, "text": "x", "words": [{"start": 0.0, "end": 0.4, "word": " That's"},
                                                         {"start": 0.5, "end": 0.9, "word": " a"},
                                                         {"start": 1.0, "end": 1.4, "word": " thirteen."},
                                                         {"start": 2.0, "end": 2.4, "word": " Nice."}]}]
    heard = heard_words_index(raw)
    assert words_as_heard({"start": 0, "end": 1.5, "text": "that's a Thirteen!"}, heard)       # punctuation, capitals
    assert not words_as_heard({"start": 0, "end": 1.5, "text": "That's a 13."}, heard)         # a word corrected
    assert not words_as_heard({"start": 0, "end": 1.5, "text": "Yes, that's a thirteen."}, heard)   # a word added
    assert words_as_heard({"start": 1.9, "end": 2.5, "text": "Nice"}, heard)                  # a split-off line
    assert not words_as_heard({"start": 5, "end": 6, "text": "Typed in"}, heard)               # Whisper heard nothing


PEOPLE = [{"sid": "SPEAKER_00", "player": "Pat", "role": "DM", "lines": 50, "nicknames": [], "character": ""},
          {"sid": "SPEAKER_01", "player": "Jo", "role": "Player", "lines": 30, "nicknames": [], "character": "Brindle Ashfoot"},
          {"sid": "SPEAKER_05", "player": "Jo", "role": "Player", "lines": 4, "nicknames": [], "character": "Brindle Ashfoot"},
          {"sid": "SPEAKER_02", "player": "Jem", "role": "Player", "lines": 20, "nicknames": ["Jemmy"], "character": "Kestrel"},
          {"sid": "SPEAKER_03", "player": "Sam", "role": "Player", "lines": 10, "nicknames": [], "character": "Ash"}]


def test_initials_resolve():
    codes = initials_lookup(PEOPLE)
    lookup = {"jem": "SPEAKER_02", "sam": "SPEAKER_03"}
    parts = parse_markup("{K} Hi | {DM} Roll | {BA} Ok | {S} Yes | {J} Me | {A} Hm | {Jem} So | {Q} No")
    sids, unknown, ambiguous = resolve_with_codes(parts, lookup, codes)
    assert sids[:4] == ["SPEAKER_02", "SPEAKER_00", "SPEAKER_01", "SPEAKER_03"]   # Kestrel, the DM, Brindle Ashfoot, Sam
    assert sids[4] == (AMBIGUOUS, "j") and ambiguous["j"] == ["SPEAKER_01", "SPEAKER_02"]   # Jo (on two ids) or Jem
    assert sids[5] == (AMBIGUOUS, "a") and ambiguous["a"] == ["SPEAKER_01", "SPEAKER_03"]   # Ashfoot or Ash
    assert sids[6] == "SPEAKER_02"                                   # a full name beats an initial
    assert unknown == ["Q"] and sids[7] is None
    assert "SPEAKER_05" not in str(codes)                            # one person on two ids counts once (most lines)


def test_an_ambiguous_initial_is_asked_once_and_cancel_changes_nothing(app, tmp_path, monkeypatch):
    ed = _editor(tmp_path)
    asked = []
    try:
        def pick(_parent, _title, text, labels, *_a):
            asked.append((text, labels))
            return labels[1], True
        monkeypatch.setattr(te.QInputDialog, "getItem", pick)
        plan, unknown = ed._markup_plan([("a", "{J} One | {S} Two"), ("b", "{J} Three | {K} Four")])
        assert unknown == [] and len(asked) == 1 and asked[0][1] == ["Jo (Brindle Ashfoot)", "Jem (Kestrel)"]
        assert [sids for _e, _p, sids in plan] == [["SPEAKER_02", "SPEAKER_03"], ["SPEAKER_02", "SPEAKER_02"]]
        # v2.76: {J} is asked every time, with the last answer selected; Cancel changes nothing
        starts = []
        def accept(_parent, _title, _text, labels, current, *_a):
            starts.append(labels[current])
            return labels[current], True
        monkeypatch.setattr(te.QInputDialog, "getItem", accept)
        plan, _unknown = ed._markup_plan([("a", "{J} One | {S} Two")])
        assert starts == ["Jem (Kestrel)"] and [sids for _e, _p, sids in plan] == [["SPEAKER_02", "SPEAKER_03"]]
        ed.forget_initials()   # forgotten: the list opens at the top again (no player's own name fits better)
        ed._markup_plan([("a", "{J} One | {S} Two")])
        assert starts[-1] == "Jo (Brindle Ashfoot)"
        monkeypatch.setattr(te.QInputDialog, "getItem", lambda *a: ("", False))
        assert ed._markup_plan([("a", "{J} One | {S} Two")]) == (None, [])
    finally:
        _close(ed)


def test_speaker_eval_rules_and_leave_one_out():
    turns = [{"start": 0.0, "end": 10.0, "speaker_id": "A"}, {"start": 10.0, "end": 20.0, "speaker_id": "B"}]
    reviewed = [{"start": 1.0, "end": 6.0, "speaker_id": "SPEAKER_01"},
                {"start": 11.0, "end": 16.0, "speaker_id": "SPEAKER_02"},
                {"start": 9.2, "end": 10.4, "speaker_id": "SPEAKER_02",          # short, mostly in A by time,
                 "words": [{"start": 10.0, "end": 10.2}, {"start": 10.2, "end": 10.38}, {"start": 9.3, "end": 9.5}]}]
    result = score(reviewed, turns)
    short = "under 1.5 s"
    assert result["overlap (today)"][short] == {"right": 0, "wrong": 1, "none": 0}
    assert result["word vote"][short] == {"right": 1, "wrong": 0, "none": 0}   # two of its three words are in B
    alone = score([{"start": 1.0, "end": 6.0, "speaker_id": "SPEAKER_01"}], turns)
    assert alone["overlap (today)"]["4 s and over"]["none"] == 1   # its own vote never counts
