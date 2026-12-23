"""v2.107: Correct names ticks all known mishearings with one click; Learn from my edits leaves everyday words out. Made-up names and lines."""
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app import edit_learning as el
from app.name_review import NameIndex


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication([])


def test_known_mishearings_are_ticked_and_nothing_else(qt):
    import app.name_review_dialog as nrd
    seg = lambda i, text, done=False: {"_edit_id": i, "start": 1.0, "speaker_id": "", "text": text, "speaker_confirmed": done}
    d = nrd.NameReviewDialog([seg("a", "I walk to Burley now"), seg("b", "And Burlo said so"), seg("c", "Then Burley left"), seg("d", "Old Burley here", True)],
                             NameIndex([{"canonical_name": "Burly", "aliases": "Burley"}]), set(), lambda s: s)
    kinds = [(s["edit_id"], s["kind"]) for s in d.suggestions]; assert ("b", "known") not in kinds and {"a", "b", "c", "d"} == {e for e, _k in kinds}
    ticked = lambda: {s["edit_id"] for r, s in enumerate(d.suggestions) if d.table.item(r, nrd.C_USE).checkState() == Qt.Checked}
    assert d.tick_known_btn.text() == "Tick known mishearings (2)" and ticked() == set()
    d.tick_known_btn.click(); assert ticked() == {"a", "c"}          # not the near miss, not the Reviewed line
    d.filter.setText("nothing like it"); assert not d.tick_known_btn.isEnabled()


def test_everyday_words_are_told_from_mishearings():
    found = [{"heard": "You", "intended": "I", "count": 10}, {"heard": "ice cream", "intended": "Ice Knife", "count": 3}, {"heard": "bear", "intended": "Bjorn", "count": 30}]
    el.add_left(found, ["Did you see it? You, you there!"] * 10 + ["the bear"] * 25 + ["I like ice cream"])
    assert [f["left"] for f in found] == [30, 1, 25] and [el.everyday(f) for f in found] == [True, False, False]
    assert not el.everyday({"heard": "x", "count": 1})   # not counted: shown


def test_the_window_leaves_them_out_and_shows_them_when_asked(qt):
    from app.corrections_dialog import LearnedCorrectionsDialog

    class Db:
        def campaign_text_correction_events(self, _c):
            ev = lambda n, a, b: {"run_id": "r", "segment_id": str(n), "event_type": "Text corrected", "before_value": a, "after_value": b}
            return [ev(n, "you go", "I go") for n in range(3)] + [ev(10 + n, "cast ice cream", "cast Ice Knife") for n in range(2)]
        def known_correction_pairs(self, _c): return []
        def reviewed_versions(self, _c): return [("rec", [{"text": "you go", "speaker_confirmed": True}] * 40 + [{"text": "ice cream", "speaker_confirmed": False}] * 90, {})]
    d = LearnedCorrectionsDialog(Db(), "c"); heard = lambda: [d.table.item(r, 1).text() for r in range(d.table.rowCount())]
    assert heard() == ["ice cream"] and d.table.item(0, 4).text() == "0" and d.show_everyday.text().endswith("(1)")   # lines not Reviewed do not count
    d._set_all(Qt.Checked); d.show_everyday.setChecked(True); assert heard() == ["you", "ice cream"] and d.table.item(0, 4).text() == "40"
    assert d.table.item(0, 0).checkState() == Qt.Unchecked   # "Tick all" before did not reach it
