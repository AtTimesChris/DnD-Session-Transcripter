"""v2.60: fixes from the v2.59 screen tests: Enter in Target / by saves it (the focus is on the list box, not its line),
the other side's Adv / Dis in a contest, flags dealt with when ticked, Look again says what changed, the summary's
damage lines show their rows in the roll finder, Correct names lists Reviewed lines last, the wheel over an open list
scrolls it. Made-up names only."""
import pytest
from app.roll_finder import against_with_adv, combat_log


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _dialog(overrides):
    from test_v254_review import _dialog as base
    return base(overrides, [])


def test_enter_in_target_box_saves_when_the_focus_is_on_the_list_box(app):
    # on screen Qt reports the editable list box as focused, not the line inside it: Enter ticked the row instead
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from app.roll_finder_dialog import C_TARGET
    for w in app.topLevelWidgets():   # windows left open by earlier tests took the focus after the first letter now and then
        w.hide()
    QTest.qWait(50)
    overrides = {}
    d = _dialog(overrides)
    d.show(); d.activateWindow(); app.processEvents()
    d.all_cols_btn.setChecked(True)   # v2.67: Target / by is in the list with ⇆ All columns
    d._expand_all(True)   # v2.61: attacks are folders
    i = next(i for i, x in enumerate(d.shown) if x.get("side") and not d.table.isRowHidden(i))
    key = d.shown[i]["key"]
    d.table.setCurrentCell(i, 0)
    box = d.table.cellWidget(i, C_TARGET)
    box.lineEdit().setFocus(); app.processEvents()
    window = d.windowHandle()
    for ch in "Zorbo":
        QTest.keyClick(window, ch)
    QTest.keyClick(window, Qt.Key_Return)
    app.processEvents()
    assert overrides.get((key, "target")) == "Zorbo"
    assert not overrides.get((key, "checked"))
    d.close()


def test_their_disadvantage_keeps_the_lower_of_two_numbers():
    against = [{"total": 14, "dropped": 9, "nat": None}, {"total": 12, "dropped": None}]
    dis = against_with_adv(against, "dis")
    assert [a["total"] for a in dis] == [9, 12] and dis[0]["dropped"] == 14
    assert against[0]["total"] == 14   # the rolls found are not changed
    assert [a["total"] for a in against_with_adv(against, "adv")] == [14, 12]
    assert [a["total"] for a in against_with_adv(against, "")] == [14, 12]


def test_short_flag_text():
    from app.roll_finder_dialog import _short_flag
    long = ("said again 00:03 after the natural 1 at 00:39:58: talk about that one? If so, choose Ignore this number")
    assert _short_flag(long) == "said again 00:03 after the natural 1 at 00:39:58 …"
    assert _short_flag("short one") == "short one"


def test_a_flag_on_a_ticked_row_is_dealt_with(app):
    overrides = {}
    d = _dialog(overrides)
    first = next(x for x in d.all_rows if x["type"] == "roll")["key"]
    original = d._link_and_flag

    def with_flag(out):   # a made-up flag on the first roll, made each time the rows are worked out
        original(out)
        next(x for x in out if x["key"] == first)["flags"].append("made-up flag for the test: check it")
    d._link_and_flag = with_flag
    d._rebuild()
    assert "1 flag(s) to check" in d.status.text()
    d._set_checked([next(x for x in d.all_rows if x["key"] == first)], True)
    x = next(x for x in d.all_rows if x["key"] == first)
    assert not x["flags"] and x["flags_done"] and "0 flag(s) to check" in d.status.text()
    assert "Dealt with" in d._note_text(x)
    d.close()


def test_look_again_with_no_edit_says_no_change(app):
    d = _dialog({})
    d._look_again()
    assert d._new_keys == set()
    d.close()


def test_combat_log_keeps_the_rows_behind_each_damage_line():
    rows = [{"kind": "damage", "key": "k1", "start": 10, "character": "Mira", "damage": 7, "vs": ""},
            {"kind": "damage", "key": "k2", "start": 20, "character": "Mira", "damage": 3, "vs": "Goblin"},
            {"kind": "taken", "key": "k3", "start": 30, "target": "Mira", "amount": 4, "vs": ""}]
    log = combat_log(rows)
    assert log["keys"][("dealt", "Mira", "(target not set)")] == ["k1"]
    assert log["keys"][("dealt", "Mira", "Goblin")] == ["k2"]
    assert log["keys"][("taken", "Mira", "(not set)")] == ["k3"]


def test_summary_damage_line_shows_its_rows_in_the_roll_finder(app):
    overrides = {}
    d = _dialog(overrides)
    keys = [x["key"] for x in d.all_rows if x["type"] == "roll"][:1]
    d._show_only(keys, "Mira, damage dealt, no target set")
    assert d.show_filter.currentData() == "only"
    assert [x["key"] for x in d.shown] == keys
    d.close()


def test_correct_names_lists_reviewed_lines_last():
    from app.name_review import NameIndex, find_suggestions
    index = NameIndex([{"canonical_name": "Agden", "aliases": ""}])
    segs = [{"_edit_id": "1", "start": 0.0, "text": "Then Agdon runs", "speaker_confirmed": True},
            {"_edit_id": "2", "start": 5.0, "text": "Agdon is here", "speaker_confirmed": False}]
    sug, skipped = find_suggestions(segs, index, set())
    assert [s["edit_id"] for s in sug] == ["2"] and skipped == 1
    sug, skipped = find_suggestions(segs, index, set(), include_reviewed=True)
    assert [(s["edit_id"], s["reviewed"]) for s in sug] == [("2", False), ("1", True)] and skipped == 1


def test_wheel_over_the_open_list_scrolls_it_and_keeps_the_mark(app):
    from PySide6.QtWidgets import QComboBox
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtCore import QPoint, QPointF, Qt
    from app.wheel_guard import install
    install(app)
    combo = QComboBox(); combo.addItems([f"Choice {n}" for n in range(60)]); combo.show(); combo.showPopup(); app.processEvents()
    view = combo.view(); view.setCurrentIndex(view.model().index(0, 0))
    inside = view.viewport().rect().center()
    ev = QWheelEvent(QPointF(inside), QPointF(view.viewport().mapToGlobal(inside)), QPoint(0, 0), QPoint(0, -120),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    app.sendEvent(view.viewport(), ev)
    view = combo.view()   # a fresh wrapper (PySide drops the old one when the event passes through the list's scroll bar)
    assert view.currentIndex().row() == 0   # the mark stays
    assert view.verticalScrollBar().value() > 0   # the list scrolled
    combo.hidePopup(); combo.close()
