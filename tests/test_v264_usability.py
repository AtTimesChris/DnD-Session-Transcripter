"""v2.64: remove a speaker, the listening choice remembered, merge rows measured at their width, stretches checked with no
rolls, the duplicate review window, Unknown speakers, editor keys into the Add roll window, the session timeline.
Made-up names only."""
import json

import pytest

from app.coverage import covered_stretch, covered_total, fight_spans, union
from app.run_import import duplicate_pairs

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def seg(t, sid, text, end=None, reviewed=False, i=None):
    return {"start": float(t), "end": float(end if end is not None else t + 2.0), "speaker_id": sid, "text": text,
            "_edit_id": i or f"e{t}", "speaker_confirmed": reviewed}


# ---- Qt-free ----------------------------------------------------------------------------------------------------------

def test_coverage_helpers():
    assert union([[10, 20], [15, 30], [40, 50]]) == [[10, 30], [40, 50]] and covered_total([[10, 20], [15, 30]]) == 20
    assert covered_stretch(100, covered=[[0, 40]], ticked_times=[60]) == [60.0, 100.0]
    assert covered_stretch(30, covered=[], ticked_times=[]) == [0.0, 30.0]
    assert fight_spans([100, 150, 400], gap=120, pad=0) == [[100, 150], [400, 400]]


def test_duplicate_pairs_with_hints():
    segs = [seg(10, "S0", "Back to the top of the order and the goblin swings", end=20, i="old"),
            seg(10.5, "S0", "Back to the top of the order", end=14, reviewed=True, i="r1"),
            seg(30, "S1", "Hello there", i="x")]
    pairs = duplicate_pairs(segs)
    assert [(segs[i]["_edit_id"], segs[j]["_edit_id"]) for i, j, _h in pairs] == [("old", "r1")]


# ---- windows ----------------------------------------------------------------------------------------------------------

def test_duplicate_review_window(app):
    from app.review_windows import DuplicateReviewDialog
    segs = [seg(10, "S0", "Back to the top of the order", end=14, reviewed=True, i="r1"),
            seg(10.2, "S1", "the top of the order", end=13, i="dup")]
    pairs = duplicate_pairs(segs)
    d = DuplicateReviewDialog(segs, pairs, lambda s: s, lambda t: f"{t:.0f}")
    assert d.removals() == []                       # every row starts on Keep both
    d._use_hints()
    assert d.removals() == ["dup"]                  # the line that only repeats, never the Reviewed one
    d.close()


def test_unknown_speakers_window(app):
    from app.review_windows import UnknownSpeakersDialog
    segs = [seg(10, "S4", "Who said this?", i="a"), seg(20, "S4", "And this.", reviewed=True, i="b"), seg(30, "S1", "Me.", i="c")]
    d = UnknownSpeakersDialog(segs, ["S1", "S4"], ["S4"], lambda s: s, lambda t: f"{t:.0f}")
    d.bulk_to.setCurrentIndex(d.bulk_to.findData("S1"))
    d._give_all()
    assert d.changes() == {"a": "S1"}               # the Reviewed line only one by one
    d.table.cellWidget(1, 4).setCurrentIndex(d.table.cellWidget(1, 4).findData("S1"))
    assert d.changes() == {"a": "S1", "b": "S1"}
    d.close()


def test_merge_rows_are_measured_at_their_width(app):
    from app.range_dialogs import RangeMergeDialog
    long = "Now we are back to the top of the turn order and the goblin looks at the fighter and says no."
    d = RangeMergeDialog([seg(10, "S1", long)], [seg(10, "", long)], 9, 25, lambda s: s or "?", lambda t: f"{t:.1f}",
                         speaker_ids=["S1"])
    d.resize(1300, 700); d.show(); app.processEvents(); app.processEvents()
    assert d.table.rowHeight(0) < 100               # it was 205 px: measured while the columns were narrow
    d.close()


# ---- the editor -------------------------------------------------------------------------------------------------------

def _editor(tmp_path, segs, speaker_map=None):
    from app.transcript_editor import TranscriptEditor
    run = {"id": "probe", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs),
           "speaker_map_json": json.dumps(speaker_map or {}), "metadata_json": "{}", "model_name": "test", "device": "cpu",
           "recording_name": "Probe"}
    return TranscriptEditor(run, backup_dir=str(tmp_path))


def test_remove_an_empty_speaker_and_one_with_lines(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox
    segs = [{"start": 0.0, "end": 1.0, "text": "a", "speaker_id": "SPEAKER_00", "speaker_confirmed": False},
            {"start": 2.0, "end": 3.0, "text": "b", "speaker_id": "SPEAKER_04", "speaker_confirmed": False},
            {"start": 4.0, "end": 5.0, "text": "c", "speaker_id": "SPEAKER_04", "speaker_confirmed": True}]
    ed = _editor(tmp_path, segs, {"SPEAKER_07": {"role": "Unknown"}})
    try:
        assert "SPEAKER_07" in ed._speaker_ids()
        answers = iter([])
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
        monkeypatch.setattr(QInputDialog, "getItem", lambda _p, _t, _l, items, *a, **k: (next(x for x in items if "SPEAKER_07" in x or "07" in x), True))
        ed.remove_speaker()
        assert "SPEAKER_07" not in ed._speaker_ids()
        picks = iter(["04", "No speaker"])
        def item(_p, _t, _l, items, *a, **k):
            want = next(picks)
            return next(x for x in items if want in x), True
        monkeypatch.setattr(QInputDialog, "getItem", item)
        ed.remove_speaker()   # Reviewed line too (Yes): both lines to no speaker, and the speaker is gone
        rows = ed._read_rows()
        assert [r["speaker_id"] for r in rows] == ["SPEAKER_00", "", ""] and not rows[2]["speaker_confirmed"]
        assert "SPEAKER_04" not in ed._speaker_ids()
    finally:
        ed._discard_unsaved = True; ed.reject()


# ---- the roll finder --------------------------------------------------------------------------------------------------

def _dialog(segs, overrides=None, saved=None):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    overrides = {} if overrides is None else overrides
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={DM}), "segments": segs, "taken": find_damage_taken(segs, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ({"s1": "Mira"}.get(sid, ""), {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira"], targets=lambda: ["Grik the Goblin"],
        speakers=lambda: [("s0", "Pat"), ("s1", "Robin")], overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None,
        save_answers=(lambda a: saved.append(a)) if saved is not None else None)
    return RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")


SEGS = [seg(10, DM, "Make a stealth check."), seg(14, "s1", "I got 18."), seg(300, DM, "Make an athletics check."),
        seg(304, "s1", "Twelve."), seg(900, DM, "Okay, that's it for tonight.")]


def test_no_rolls_up_to_here(app, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    ov, saved = {}, []
    d = _dialog(SEGS, ov, saved)
    heads = [x for x in d.all_rows if x.get("role") == "check"]
    d._cover_to(float(heads[1]["start"]) - 0.5)
    assert not any(f == "covered" for (_k, f) in ov)          # the first roll is not ticked yet: refused
    ov[(heads[0]["key"], "checked")] = "1"; d._rebuild()
    d._cover_to(float(heads[1]["start"]) - 0.5)
    cov = [v for (_k, f), v in ov.items() if f == "covered"]
    assert len(cov) == 1 and cov[0].startswith(f"{float(heads[0]['start']):.1f}-")
    assert "% of the session checked" in d.progress.text()
    assert saved and any(b >= float(heads[1]["start"]) - 1 for _a, b in saved[-1]["stretches"])   # counted when scoring
    d.close()


def test_the_timeline_and_jumping(app):
    d = _dialog(SEGS)
    assert d.timeline.length > 900 and len(d.timeline.marks) >= 2
    d._jump_to_time(300)
    assert abs(float(d.shown[d.table.currentRow()]["start"]) - 300) < 20
    d.close()


def test_editor_keys_fill_the_add_roll_window(app):
    from app.roll_finder_dialog import AddRollDialog
    far = seg(500, "s1", "A line far away.")
    dlg = AddRollDialog(["Mira"], "x", "00:00:14", None, lines=[seg(14, "s1", "x")], anchor_id="e14", editor_line=lambda: far)
    dlg.kind.setCurrentText("Attack roll")
    dlg.take_editor_line_for("target")
    assert dlg.slot["target"].currentData() == "e500"
    dlg.kind.setCurrentText("Loot")
    dlg.take_editor_line_for("damage")                     # loot has no damage line: nothing changes
    assert not dlg.slot["damage"].currentData()
    dlg.close()


def test_remove_one_and_the_other_takes_both_times(app):
    from app.review_windows import DuplicateReviewDialog
    segs = [seg(10, "S0", "Back to the top of the order", end=14, reviewed=True, i="r1"),
            seg(12, "S1", "the top of the order", end=17, i="dup")]
    d = DuplicateReviewDialog(segs, duplicate_pairs(segs), lambda s: s, lambda t: f"{t:.0f}")
    d._rem(0).setCurrentIndex(d._rem(0).findData("b"))
    assert d.removals() == ["dup"] and d.new_times() == {}            # Remove B, own times: A keeps its times
    d._times(0).setCurrentIndex(d._times(0).findData("end"))
    assert d.new_times() == {"r1": (10.0, 17.0)}                      # only the later end
    d._times(0).setCurrentIndex(d._times(0).findData("start"))
    assert d.new_times() == {"r1": (10.0, 14.0)}                      # its start is already the earlier one
    d.close()


def test_one_row_per_long_line_and_line_up_by_words(app):
    from app.review_windows import DuplicateReviewDialog
    long = seg(100, "S3", "You might say so, yeah. If you have advantage, you'll sneak it out.", end=102.56, i="old")
    long["words"] = [{"word": w, "start": t, "end": t + 0.15} for w, t in
                     [(" You", 100.0), (" might", 100.52), (" say", 100.62), (" so,", 100.77), (" yeah.", 100.97), (" If", 101.32),
                      (" you", 101.47), (" have", 101.57), (" advantage,", 101.72), (" you'll", 101.97), (" sneak", 102.12)]]
    b1 = seg(100.61, "S3", "I might say so yeah", end=101.45, reviewed=True, i="b1")
    b2 = seg(101.45, "S1", "If you have advantage you have sneak attack", end=102.85, reviewed=True, i="b2")
    segs = [long, b1, b2]
    d = DuplicateReviewDialog(segs, duplicate_pairs(segs), lambda s: s, lambda t: f"{t:.0f}")
    assert len(d.groups) == 1 and d.groups[0]["main"] == 0 and len(d.groups[0]["partners"]) == 2
    d._use_hints()
    assert d.removals() == ["old"]
    t = d.new_times()
    assert t["b1"][0] == 100.52 and t["b1"][1] <= 101.45 and "b2" not in t or t["b2"][0] >= t["b1"][1]
    d.close()


def test_a_time_that_would_overlap_a_neighbour_is_refused():
    from app.dedupe import plan_times
    segs = [seg(10, "S0", "a", end=12, i="a"), seg(12, "S1", "b", end=14, i="b"), seg(9, "S2", "gone", end=15, i="g")]
    ok, refused = plan_times(segs, ["g"], {"a": (9.0, 13.0)})
    assert ok == {} and refused == ["a"]


def test_lines_you_removed_are_not_brought_back(app):
    from app.dedupe import fingerprint, matches_removed
    from app.run_import import import_reviewed
    gone = seg(50, "S1", "And you still have a bonus, actually.", i="x")
    removed = [fingerprint(gone)]
    assert matches_removed(seg(51.2, "S2", "And you still have a bonus, actually"), removed)
    assert not matches_removed(seg(80, "S2", "And you still have a bonus, actually"), removed)
    src = [dict(gone, speaker_id="SPEAKER_01", speaker_confirmed=True)]
    tgt = [seg(10, "SPEAKER_00", "hello", i="t1")]
    new, _m, report = import_reviewed(src, {}, tgt, {}, copy_text=True, skip_lines=removed)
    assert report["skipped_removed_before"] == 1 and len(new) == 1


def test_the_editor_applies_review_choices_to_the_transcript_as_it_is_now(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    segs = [{"start": 10.0, "end": 14.0, "text": "a b c", "speaker_id": "SPEAKER_00", "speaker_confirmed": True},
            {"start": 12.0, "end": 17.0, "text": "b c", "speaker_id": "SPEAKER_01", "speaker_confirmed": False}]
    ed = _editor(tmp_path, segs)
    try:
        rows = ed._read_rows()
        ed._apply_duplicate_review([rows[1]["_edit_id"]], {rows[0]["_edit_id"]: (10.0, 17.0)})
        after = ed._read_rows()
        assert len(after) == 1 and (after[0]["start"], after[0]["end"]) == (10.0, 17.0)
    finally:
        ed._discard_unsaved = True; ed.reject()
