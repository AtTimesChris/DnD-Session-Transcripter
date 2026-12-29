"""v2.130: the Roll finder window: the rarer buttons in one menu, E edits, Your changes with one line for what was set together. Made-up names only."""
import pytest

from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


SEGS = [seg(10, DM, "Give me a stealth check."), seg(14, "s1", "Fifteen."), seg(200, DM, "Give me an insight check."), seg(204, "s2", "Nine.")]


def test_the_more_menu_does_what_the_buttons_did(app):
    d = _dialog(SEGS, {}); acts = {a.text(): a for a in d.more_menu.actions() if a.text()}
    assert {"✓ No rolls up to here", "Your changes…", "What you corrected…", "↻ Look again", "Players and characters…", "Campaign summary…", "Open all", "Close all", "Group under attacks", "ⓘ Help"} <= set(acts)
    acts["Group under attacks"].trigger(); assert not d.group.isChecked(); d.group.setChecked(True); assert acts["Group under attacks"].isChecked()
    acts["Open all"].trigger(); assert d._expanded; acts["Close all"].trigger(); assert not d._expanded
    d.close()


def test_e_opens_the_roll(app):
    from app.roll_finder_dialog import AddRollDialog
    d = _dialog(SEGS, {}); d.table.setCurrentCell(0, 0); d._key_edit()
    assert d._add_dlg.isVisible() and d._add_dlg.who.currentText() == "Mira"; d._add_dlg.reject()
    assert not any(w.isVisible() for w in d.findChildren(AddRollDialog)); d.close()


def test_what_was_set_in_one_go_is_one_line_and_is_undone_in_one(app):
    from app.roll_finder_dialog import YourChangesDialog
    d = _dialog(SEGS, {}); x = next(x for x in d.all_rows if x["type"] == "roll" and x.get("result"))
    items = [{"key": x["key"], "field": f, "value": v, "row": x, "when": "2026-12-28T21:28:19", "t": 14.0} for f, v in (("who", "Mira"), ("adv", "-"), ("checked", "1"))]
    items.append({"key": x["key"], "field": "outcome", "value": "pass", "row": x, "when": "2026-12-28T20:00:00", "t": 14.0})
    w = YourChangesDialog(items, lambda t: "00:00:14.000"); assert w.table.rowCount() == 2
    said = w.table.item(0, 4).text(); assert "Who: Mira" in said and "Adv / Dis: Normal" in said and "✓ Checked" in said and w.table.item(0, 3).text() == "Stealth check"
    w.boxes[0].setChecked(True); assert len([it for r, b in enumerate(w.boxes) if b.isChecked() for it in w.together[r]]) == 3
    w.close(); d.close()


def _menu(d, x, monkeypatch, choose=None):
    """What right-click offers on a row: ([first menu], [under More]); choose: the text to press."""
    import PySide6.QtWidgets as W
    seen, QMenu = {}, W.QMenu

    def run(menu, *_a):
        seen["top"] = [a.text().split("\t")[0] for a in menu.actions() if a.text()]; seen["more"] = [a.text() for m in menu.findChildren(QMenu) if m.title() == "More" for a in m.actions()]
        return next((a for a in menu.actions() if a.text().split("\t")[0] == choose), None)
    monkeypatch.setattr(W, "QMenu", type("Menu", (QMenu,), {"exec": run})); d._expand_all(True); i = next(i for i, y in enumerate(d.shown) if y["key"] == x["key"])
    d.table.scrollToItem(d.table.item(i, 0)); d._table_menu(d.table.visualItemRect(d.table.item(i, 0)).center())
    return seen["top"], seen["more"]


def test_edit_comes_first_and_the_rare_ones_are_under_more(app, monkeypatch):
    d = _dialog(SEGS, {}); d.show(); app.processEvents(); x = next(x for x in d.all_rows if x["type"] == "roll" and x.get("result"))
    top, more = _menu(d, x, monkeypatch, "Edit roll…"); assert top[0] == "Edit roll…" and len(top) <= 8 and "Write the note from the details" in more and d._add_dlg.isVisible()
    d._add_dlg.reject(); d.close()
