"""v2.139: two doubled lines merged into one, kept out of Tidy times, and found by Missed speech (made-up data)."""
import json

import pytest
from PySide6.QtWidgets import QMessageBox

from app import dedupe, line_times as lt, missed_speech as ms
from app.run_import import duplicate_pairs
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v2137_times import editor, line   # noqa: F401 (fixture)


def test_the_words_of_two_lines_as_one():
    t = lambda a, b, **k: dedupe.merged_text(line("a", 0, 1, a, done=k.get("ra", False)), line("b", 0, 1, b, done=k.get("rb", False)))
    assert t("Two days.", "They count that as two days.") == "They count that as two days."
    assert t("I open the old door", "the old door slowly") == "I open the old door slowly"
    assert t("We go to the tower now", "We go to the towel now") == "We go to the tower now"
    assert t("We go to the tower now", "We go to the towel now", rb=True) == "We go to the towel now"
    assert t("Yes.", "yes", rb=True) == "yes" and t("Roll for it.", "Did you buy milk?") == "Roll for it. Did you buy milk?"


def test_which_line_stays():
    a, b = line("a", 0, 1, "one two three"), line("b", 0, 1, "one", done=True)
    assert dedupe.kept_of(a, b) is b and dedupe.kept_of(a, dict(b, speaker_confirmed=False)) is a


def test_doubled_lines_are_not_the_same_as_talking_at_once():
    x = [line("a", 0, 2, "Roll for it."), line("b", 0.5, 3, "Did you buy the milk?", "S1", done=True), line("c", 10, 12, "Over there now."), line("d", 10.2, 11.8, "over there")]
    assert len(duplicate_pairs(x)) == 2 and dedupe.doubled_ids(x) == {"c", "d"}


def test_a_doubled_line_gets_no_new_times():
    a = line("a", 10, 12); f = {"a": {"start": 10, "end": 13.0, "p": 0.9, "over": False, "was": (10, 12)}}
    assert lt.rows([a], f)[0]["clear"]
    r, = lt.rows([a], f, doubled={"a"}); assert (r["new_end"], r["moved"], r["double"], r["clear"], r["short"]) == (12, "", True, False, (10, 13.0))


def test_missed_speech_knows_words_said_twice_over_and_a_line_at_that_moment():
    there = [line("a", 10.7, 11.4, "We'll go north")]; h = dict(start=10.6, end=12.0, text="we'll go north we'll go north", group="", words=[])
    assert ms.repeats(h, there) and ms.without_repeats([h], there) == []
    assert not ms.repeats(dict(h, text="no no"), [line("a", 10, 12, "yes")]) and ms._once(["a", "b", "a"]) == ["a", "b", "a"]
    h = dict(start=10.8, end=11.2, text="Is it?", group="", words=[]); near = [line("a", 10, 12, "It isn't.")]
    assert ms.without_repeats([h], near)[0]["beside"] == "It isn't." and "beside" not in ms.without_repeats([dict(h, over=True)], near)[0]
    assert "beside" not in ms.without_repeats([dict(h, start=11.8, end=13)], near)[0]


def test_the_missed_speech_list_does_not_tick_it(app):
    from PySide6.QtCore import Qt
    from app.review_windows import MissedSpeechDialog
    d = MissedSpeechDialog([dict(start=1, end=2, text="over the hill", group="", words=[]), dict(start=5, end=6, text="under the hill", group="", words=[], beside="under a hill")], str, str)
    assert [d.table.item(r, 0).checkState() for r in (0, 1)] == [Qt.Checked, Qt.Unchecked] and "under a hill" in d.table.item(1, 2).toolTip()
    d.table.item(1, 0).setCheckState(Qt.Checked); d._order(); assert d.table.item(1, 0).checkState() == Qt.Checked; d.close()   # your tick stays


@pytest.fixture
def doubled(editor, monkeypatch):
    """Lines e0 (0 to 2) and e1 (1.2 to 3.4, Reviewed) hold the same words."""
    ed = editor; ed._set_row_text(0, "open the old door"); ed._set_row_text(1, "the old door slowly")
    ed._cw(1, 0).setText("00:00:01.200"); ed._cw(1, 1).setText("00:00:03.400")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes)); return ed


def choose(d, r=0):
    d._rem(r).setCurrentIndex(d._rem(r).findData("merge"))


def test_merging_two_lines(doubled):
    ed = doubled; d = ed.review_duplicates("e1"); w, who, words, _k, _g = d.merging[0]
    assert d.table.currentRow() == 0 and w.isHidden() and d.merges() == []
    choose(d); assert w.isVisibleTo(d) and words.text() == "open the old door slowly" and d._times(0).currentData() == "both"
    words.setText("I open the old door, slowly."); d.accept()
    rows = ed._read_rows(); assert "e0" not in [s["_edit_id"] for s in rows]
    me = next(s for s in rows if s["_edit_id"] == "e1"); assert (me["start"], me["end"], me["text"], me["speaker_confirmed"]) == (0, 3.4, "I open the old door, slowly.", True)
    ed.undo(); assert [s["text"] for s in ed._read_rows()][:2] == ["open the old door", "the old door slowly"]


def test_no_merge_chosen_after_all(doubled):
    d = doubled.review_duplicates(); choose(d); d._rem(0).setCurrentIndex(0)
    assert d.merging[0][0].isHidden() and d.removals() == [] and d.new_times() == {} and d.merges() == [] and d._times(0).currentData() == "own"; d.reject()


def test_words_corrected_meanwhile_are_not_lost(doubled):
    ed = doubled; d = ed.review_duplicates(); choose(d); ed._set_row_text(0, "open the very old door"); d.accept()
    assert [s["text"] for s in ed._read_rows()][:2] == ["open the very old door", "the old door slowly"]


def test_tidy_times_sends_you_to_review_duplicates(doubled):
    ed = doubled; f = {s["_edit_id"]: {"start": s["start"], "end": s["end"], "p": 0.9, "over": False, "was": [s["start"], s["end"]]} for s in ed._read_rows()}
    f["e0"]["end"] = 2.9; f["e3"]["end"] = 18.0; ed._times_heard({"found": f, "seconds": 1}); w = ed._times_win
    assert w.table.item(0, 3).text() == "Possible duplicate" and w.dup_btn.isVisibleTo(w) and w.dup_btn.text() == "Review duplicates (1)…" and w.buttons["short"].text() == "New times anyway"
    w.take_one(); assert ed._read_rows()[0]["end"] == 2.0 and "repeats another" in w.note.text()
    opened = []; w.desk.duplicates = lambda i: opened.append(ed.review_duplicates(i)); w.duplicates()
    choose(opened[0]); opened[0].accept(); assert [r["id"] for r in w.all] == ["e3"] and not w.dup_btn.isVisibleTo(w); w.close()


def test_new_times_anyway(doubled):
    ed = doubled; f = {"e0": {"start": 0, "end": 2.9, "p": 0.9, "over": False, "was": [0, 2]}}
    ed._times_heard({"found": f, "seconds": 1}); ed._times_win.shorten(); assert ed._read_rows()[0]["end"] == 2.9; ed._times_win.close()
