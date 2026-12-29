"""v2.136: a shorter Show list, windows that fit a small screen, words that only sound like a name, and your ticks before a list made from text (made-up data)."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import roll_eval, show_list, sound_names
from app.name_review import NameIndex
from tests.test_v284_editor_tools import app, make, settle   # noqa: F401 (fixtures)


# ---- the Show list
def test_the_show_list_opens_short_and_a_click_brings_the_rest(make, app):   # noqa: F811
    ed = make(); f, view = ed.speaker_filter, ed.speaker_filter.view()
    shown = lambda: [f.itemData(i) for i in range(ed._fixed_filters) if not view.isRowHidden(i) and f.itemData(i)]
    few = [k for _h, rows in show_list.GROUPS[:show_list.SHORT] for k, _l, _t in rows]
    assert shown() == few and len(few) == 9
    f.setCurrentIndex(0); seen = set()
    for _ in range(f.count()):
        seen.add(f.currentData()); QTest.keyClick(f, Qt.Key_Down)
    assert "talk:chat" not in seen and set(few) <= seen   # the arrow keys pass over what is not in sight
    f.setCurrentIndex(0); f.showPopup(); app.processEvents(); at = QPointF(view.visualRect(f.model().index(ed._filter_more, 0)).center())
    for kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
        QApplication.sendEvent(view.viewport(), QMouseEvent(kind, at, view.viewport().mapToGlobal(at), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    settle(app); assert len(shown()) == 28 and f.currentData() == "all" and ed._every_action.isChecked() and f.itemText(ed._filter_more) == show_list.FEWER
    f.hidePopup(); again = make(); assert again._every_choice   # remembered
    again._every_action.setChecked(False); assert again.speaker_filter.view().isRowHidden(again.speaker_filter.findData("short"))


def test_a_choice_out_of_sight_can_still_be_set_by_the_program(make):   # noqa: F811
    ed = make(); f = ed.speaker_filter; f.setCurrentIndex(f.findData("short")); assert f.currentData() == "short"
    ed._refresh_filter_speakers(); assert f.currentData() == "short"


# ---- small windows
def test_a_small_editor_gives_its_room_to_the_lines(make, app):   # noqa: F811
    ed = make(); wide = [w for w in (ed.tool_rolls_btn, ed.check_btn, ed.volume_slider, *ed.action_btns, ed.panel_btn)]
    assert all(w.isVisible() for w in wide) and not ed.small_tools_btn.isVisible()
    ed.resize(960, 600); settle(app); lines = ed.table.height()
    assert ed.small_tools_btn.isVisible() and not any(w.isVisible() for w in wide) and lines > 340
    menu = [a.text() for a in ed.lines_btn.menu().actions() if a.isVisible() and a.text()]; assert menu[:4] == ["＋ Add below", "Split at cursor", "Merge previous", "Remove"]
    ed.small_tools_btn.click(); settle(app); assert ed.tool_rolls_btn.isVisible() and ed.volume_slider.isVisible() and not ed.action_btns[0].isVisible() and ed.table.height() < lines
    ed.resize(1450, 900); settle(app)
    assert all(w.isVisible() for w in wide) and not ed.small_tools_btn.isVisible() and "Remove" not in [a.text() for a in ed.lines_btn.menu().actions() if a.isVisible()]


def test_the_command_in_the_menu_does_what_the_button_did(make, app):   # noqa: F811
    ed = make(); ed.resize(960, 600); settle(app); ed.table.selectRow(2); n = ed.table.rowCount()
    next(a for a in ed.lines_btn.menu().actions() if a.text() == "＋ Add below").trigger(); assert ed.table.rowCount() == n + 1


# ---- words that sound like a name
def found(text, names=("Brogdan", "Ray of Frost", "Booming Blade"), counts=None, confirmed=False, **k):
    index = NameIndex([{"canonical_name": n, "category": "Spell" if " " in n else "NPC"} for n in names], **k)
    segs = [{"_edit_id": "a", "start": 1.0, "speaker_id": "S", "text": text, "speaker_confirmed": confirmed}]
    return [(s["heard"], s["options"][0]) for s in sound_names.find(segs, index, counts or {})]


def test_words_that_sound_like_a_name_are_offered():
    assert found("I cast rare frost at him") == [("rare frost", "Ray of Frost")]
    got = found("then brogadan runs, and I boom in blade"); assert ("brogadan", "Brogdan") in got and ("boom in blade", "Booming Blade") in got


def test_what_is_right_or_ordinary_or_reviewed_is_left_alone():
    assert found("Ray of Frost on Brogdan, with booming blades") == []
    assert found("brogadan", counts={"brogadan": 9}) == [] and found("rare frost", confirmed=True) == []
    assert found("so rare. Frost is cold") == []   # two sentences are not one name
    assert found("rare frost", rejected_pairs=[("rare frost", "Ray of Frost")]) == []


def test_tick_all_shown_leaves_them(app):   # noqa: F811
    from app.name_review_dialog import NameReviewDialog
    index = NameIndex([{"canonical_name": "Bramblewick", "category": "Location"}, {"canonical_name": "Ray of Frost", "category": "Spell"}]); index.lower_counts, index.sheet_names = {}, []
    segs = [{"_edit_id": "a", "start": 1.0, "end": 2.0, "speaker_id": "S", "text": "We saw rare frost at Brambelwick", "speaker_confirmed": False}]
    d = NameReviewDialog(segs, index, set(), lambda s: s, None, None)
    assert [s["kind"] for s in d.suggestions] == ["near", "sound"]
    d._set_all(Qt.Checked, shown_only=True); assert [c["heard"] for c in d.ticked()] == ["Brambelwick"]
    d.by_sound.setChecked(False); assert [s["kind"] for s in d.suggestions] == ["near"]


# ---- the score
def test_your_ticks_go_before_a_list_made_from_the_text():
    draft, ticks = {"start": 100, "end": 400, "checked": False, "rolls": []}, lambda *s: {"checked": True, "stretches": [list(x) for x in s]}
    left = lambda *s: (roll_eval.not_heard_yet(draft, ticks(*s)) or {}).get("heard")
    assert left((150, 200)) == [[150, 200]] and left((0, 250), (500, 600)) == [[0, 250]] and left((500, 600)) == []
    assert left((90, 260), (265, 420)) is None   # all heard: the list is not used any more
    assert roll_eval.not_heard_yet(draft, None) is draft and roll_eval.not_heard_yet(draft, {"use": False, "stretches": [[0, 999]]}) is draft
    answers = [{"t": t, "who": "?", "kind": "attack", "total": n, "outcome": None, "nat": None} for t, n in ((110, 12), (160, 15), (300, 9))]
    rows = [{"type": "roll", "start": t, "kind": "roll", "check": ("attack", ""), "result": {"total": n}} for t, n in ((110, 12), (160, 15), (170, 4), (350, 7))]
    whole, part = (roll_eval.score_stretches(dict(d, rolls=answers), rows)["counts"] for d in (draft, roll_eval.not_heard_yet(draft, ticks((150, 200)))))
    assert (whole["answers"], whole["found"], whole["missed"], whole["not a roll"]) == (3, 2, 1, 1) and (part["answers"], part["found"], part["missed"], part["not a roll"]) == (2, 1, 1, 1)
    yours = {"start": 1, "checked": True}; assert roll_eval.not_heard_yet(yours, ticks((0, 9))) is yours


def test_the_check_compares_shares_as_your_ticks_change_the_number_of_answers():
    n = lambda found, answers: {"TOTAL": {"found": found, "answers": answers}}
    assert not roll_eval.worse_than(n(80, 96), n(76, 91)) and roll_eval.worse_than(n(80, 96), n(75, 96)) and roll_eval.worse_than(n(9, 10), n(20, 25))
