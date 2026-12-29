"""v2.138: Tidy times never cuts off speech that no line has, shows what is said around a line, and adds words that are missing (made-up data)."""
import json

import pytest

from app import line_times as lt
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v2137_times import editor, line   # noqa: F401 (fixture)

A, B = "S0", "S1"


def was(s, start=None, end=None, **k):
    return {s["_edit_id"]: {"start": start if start is not None else s["start"], "end": end if end is not None else s["end"], "p": 0.8, "over": False, "was": (s["start"], s["end"]), **k}}


def test_a_pause_with_unwritten_words_after_it_is_not_cut_off():
    a, b = line("a", 10, 16, "I need lanterns."), line("b", 18, 20, "Too many.", B)
    turns = [(10, 11, A), (12.5, 13.5, A), (15.0, 16.5, A), (18, 20, B)]
    r, = lt.rows([a, b], was(a, end=11.2), turns=turns)
    assert (r["new_start"], r["new_end"], r["missing"], r["clear"], r["moved"], r["short"]) == (10, 16.5, True, False, "end", (10, 11.2))
    late = line("b", 16.2, 20, "Too many.", B); assert lt.rows([a, late], was(a, end=11.2), turns=turns)[0]["new_end"] == 16.2   # not into the next line for so little
    r, = lt.rows([a, b], was(a, end=11.2), turns=[(10, 11, A), (12.5, 13.5, A)]); assert r["missing"] and r["moved"] == ""   # nobody talks at its end


def test_it_is_made_shorter_when_nobody_talks_or_another_line_has_it():
    a, b = line("a", 10, 16, "I need lanterns."), line("b", 12.4, 13.6, "How many?", B)
    assert lt.rows([a], was(a, end=11.2), turns=[(10, 11.1, A)])[0]["new_end"] == 11.2
    r = lt.rows([a, b], was(a, end=11.2), turns=[(10, 11, A), (12.5, 13.5, B)])[0]; assert r["new_end"] == 11.2 and not r["missing"] and r["clear"] is False   # 4.8 s is far
    s = line("c", 10, 12.5); assert lt.rows([s], was(s, end=11), turns=[(10, 11, A)])[0]["clear"] and not lt.rows([s], was(s, end=11))[0]["clear"]   # not checked without voices


def test_words_missing_before_the_line_and_a_longer_line_as_before():
    a = line("a", 10, 14); r, = lt.rows([a], was(a, start=12.5), turns=[(9.4, 11, A), (12.5, 14, A)])
    assert r["missing"] and r["new_start"] == 9.4 and r["new_end"] == 14
    r, = lt.rows([a], was(a, end=15), turns=[(9.4, 11, A)]); assert r["new_end"] == 15 and not r["missing"]


def test_gaps_and_the_names_of_the_voice_groups():
    assert lt.gaps([(0, 10, "g")], [(2, 4), (3, 6)], 0, 9) == [(0, 2, "g"), (6, 9, "g")]
    assert lt.gaps([(0, 10, "g")], [(0.3, 9)], 0, 9, least=0.4) == []
    lines = [line("a", 0, 5, who=A), line("b", 5, 6, who=B)]
    assert lt.group_names([(0, 5, "g7"), (5, 6, "g2")], lines) == {"g7": A, "g2": B}


def test_what_is_around_a_line():
    a, b = line("a", 10, 16, "I need lanterns."), line("b", 18, 20, "Too many.", B); turns = [(10, 11, A), (12.5, 13.5, B), (18, 20, B)]
    r, = lt.rows([a, b], was(a, end=11.2), turns=turns); got = lt.around([a, b, line("far", 60, 62)], turns, r)
    assert [(x["id"], x["me"]) for x in got] == [("a", True), (None, False), ("b", False)] and (got[1]["start"], got[1]["speaker_id"]) == (12.5, B)


@pytest.fixture
def tidy(editor):
    """Line e0 (0 to 2 s) with its words heard in the first half second only; someone talks from 1 to 2.6 and at 3.2 to 4."""
    ed = editor; ed._times_turns_kept = [(0, 0.5, A), (1.0, 2.6, A), (3.2, 4.0, "")]
    f = {s["_edit_id"]: {"start": s["start"], "end": s["end"], "p": 0.9, "over": False, "was": [s["start"], s["end"]]} for s in ed._read_rows()}
    f["e0"]["end"] = 0.6; f["e2"]["end"] = 13.0
    ed._times_heard({"found": f, "seconds": 1}); return ed, ed._times_win


def ends(ed):
    return [s["end"] for s in ed._read_rows()]


def test_the_window_shows_it_and_plays_it(tidy):
    ed, w = tidy; r = w.row()
    assert r["id"] == "e0" and r["missing"] and w.table.item(0, 3).text() == "Words missing" and w.buttons["short"].isVisibleTo(w)
    kinds = [w.around.item(n, 2).text() for n in range(w.around.rowCount())]; assert kinds.count("Someone talks here, no line has it") == 2 and "line number 1" in kinds
    w.around.setCurrentCell(kinds.index("line number 1"), 0); w.hear_near(); assert ed.player.spans[-1] == [5000, 7000] and not w.around_btns["listen"].isEnabled()
    w.hear_around(); assert ed.player.spans[-1][0] == 0
    w.go_near(); assert ed._row_segment(ed.table.currentRow())["_edit_id"] == "e1"
    assert "Words missing (1)" in [w.group.itemText(i) for i in range(w.group.count())] and w.all_btn.text() == "Take all clear ones (1)…"
    w.take_one(); assert ends(ed)[0] == pytest.approx(2.6); assert not w.buttons["short"].isVisibleTo(w); w.close()


def test_shorten_anyway(tidy):
    ed, w = tidy; w.shorten(); assert ends(ed)[0] == 0.6 and w.row()["id"] == "e2"; w.close()


def test_listening_for_the_missing_words(tidy):
    ed, w = tidy; asked = []
    ed.listen_quietly = lambda what, a, b: (asked.append((what, a, b)), setattr(ed, "listening", {"state": "on", "text": "piece 1"}))
    w.listen(); assert asked == [("again", 0, 2.6)] and w.poll.isActive() and not w.around_btns["listen"].isEnabled()
    w._listened(); assert w.note.text() == "piece 1"
    ed.listening = {"state": "done", "result": {"lines": [{"id": "e0", "now": ["some more of line number 0"]}, {"id": "e1", "now": ["no"]}],
                                                "new": [{"start": 0.5, "end": 1.5, "text": "of line", "group": "", "words": [], "rough": True}, {"start": 3.2, "end": 4.0, "text": "over here", "group": "g", "words": []}]}}
    w._listened(); assert w.offers_box.count() == 2 and w.offers.isVisibleTo(w)
    from PySide6.QtWidgets import QComboBox, QPushButton
    before = json.dumps([s["text"] for s in ed._read_rows()]); assert "more of" not in before
    first, second = w.offers_box.itemAt(0).widget(), w.offers_box.itemAt(1).widget()
    first.findChild(QPushButton).click(); assert ed._row_text(0) == "some more of line number 0" and w.row()["id"] == "e0" and not w.row()["missing"] and w.row()["new_end"] == 2.6
    box = second.findChild(QComboBox); box.setCurrentIndex(box.count() - 1); second.findChild(QPushButton).click()
    new = next(s for s in ed._read_rows() if s["text"] == "over here"); assert new["start"] == 3.2 and not new["speaker_confirmed"] and new["speaker_id"] == box.currentData()
    ed.undo(); assert "over here" not in [s["text"] for s in ed._read_rows()]; w.close()


def test_why_it_cannot_listen_and_going_on_meanwhile(tidy):
    ed, w = tidy
    def no(*_a): raise ValueError("Busy.")
    ed.listen_quietly = no; w.listen(); assert w.note.text() == "Busy." and not w.poll.isActive()
    ed.listen_quietly = lambda *a: setattr(ed, "listening", {"state": "on"}); w.listen(); w.table.setCurrentCell(1, 0)
    ed.listening = {"state": "done", "result": {"lines": [], "new": []}}; w._listened(); assert "go back to it" in w.note.text() and w.offers.isHidden(); w.close()


def test_words_of_a_line_changed_since_are_not_replaced(tidy):
    ed, w = tidy; r = w.row(); ed._set_row_text(0, "corrected meanwhile")
    assert w.desk.use_words(r, "other") is False and ed._row_text(0) == "corrected meanwhile"; w.close()
