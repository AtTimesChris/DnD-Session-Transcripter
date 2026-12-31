"""v2.128: initiative is one roll of the whole table: one folder for a fight, one number for each person. Made-up names only."""
import json

import pytest

from app import initiative as I
from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


FIGHT = [seg(100, DM, "Roll for initiative."), seg(104, "s1", "Sixteen."), seg(108, "s1", "He's got a 20."), seg(112, "s1", "He got 24."),
         seg(160, DM, "Give me the fastest."), seg(166, "s2", "Twelve, nineteen sorry?"), seg(900, "s1", "Are we still in initiative?"),
         seg(1500, DM, "Okay, roll initiative."), seg(1504, "s1", "7."), seg(1506, "s2", "11.")]


def _init(d, n=0):
    return [x for x in d.all_rows if x.get("role") == "initiative"][n]


@pytest.mark.parametrize("text, call", [("Shh, roll for initiative.", True), ("Initiative!", True), ("What's your initiative?", True), ("Are we still in initiative?", False),
                                        ("Don't worry about initiative, just run.", False), ("I only ever do my initiative on that.", False)])
def test_a_call_or_only_talk(text, call):
    assert I.is_call(text) is call and I.is_talk(text) is not call


def test_somebody_elses_number():
    assert I.about_another("He’s got a 20.") and I.about_another("She rolled 5") and not I.about_another("I got 19") and not I.about_another("Sixteen.")


def test_one_folder_for_each_fight_and_one_number_for_each_person(app):
    d = _dialog(FIGHT, {}); heads = [x for x in d.all_rows if x.get("role") == "initiative"]
    assert len(heads) == 2 and heads[0]["who"] == "Mira 16" and heads[1]["who"] == "Tov 11  ·  Mira 7"
    _rows, parent, _kids = d._grouped(d.all_rows)
    own = next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e104"); assert parent[own["key"]] == heads[0]["key"]
    other = [x for x in d.all_rows if x.get("initiative_other")]; assert [I.number(x) for x in other] == [20, 24]
    assert all(parent[parent[x["key"]]] == heads[0]["key"] and not x["character"] for x in other)
    counted = [r["total"] for r in d.log_rows() if r["check_kind"] == "initiative" and r["kind"] == "roll"]; assert counted == [16, 7, 11]
    assert not any("still in" in str(x["event"].get("ask_text")) for x in d.all_rows if x["type"] == "roll")
    d.close()


def test_a_tick_changes_no_figure(app):
    ov = {}; d = _dialog(FIGHT, ov); before = [(r["kind"], r["character"], r["total"]) for r in d.log_rows()]
    d._set_checked(d._with_rows_under(_init(d)), True); d._rebuild()
    assert [(r["kind"], r["character"], r["total"]) for r in d.log_rows()] == before
    d.close()


def test_a_number_you_gave_somebody_counts(app):
    ov = {}; d = _dialog(FIGHT, ov); x = next(x for x in d.all_rows if x.get("edit_id") == "e108" and x["type"] == "roll")
    d._set_who(x["key"], "Tov"); d._rebuild(); assert _init(d)["who"] == "Tov 20  ·  Mira 16"
    d.close()


def test_the_folder_follows_who_without_a_tick(app):
    """v2.148.5: its line kept the old order until the next tick. Chosen in the row's own list, nothing else pressed."""
    from PySide6.QtTest import QTest
    from app.roll_finder_dialog import C_WHO
    ov = {}; d = _dialog(FIGHT, ov); d.show(); d._expand_all(True)
    at = lambda key: next(i for i, x in enumerate(d.shown) if x["key"] == key)
    line = lambda: d.table.item(at(_init(d)["key"]), C_WHO).text()
    key = next(x["key"] for x in d.all_rows if x.get("edit_id") == "e108" and x["type"] == "roll"); assert line() == "Mira 16"
    box = d.table.cellWidget(at(key), C_WHO); box.setCurrentText("Tov"); box.activated.emit(box.currentIndex()); QTest.qWait(500)
    assert line() == "Tov 20  ·  Mira 16" and not d._behind
    d.apply_btn.setEnabled(False)   # the line's speaker, offered with it, is left
    d.close()


def _boxes(d):
    """What every box of the list shows: its text, its choices, its hint, its look."""
    from PySide6.QtWidgets import QComboBox
    out = []
    for i in range(d.table.rowCount()):
        for c in range(d.table.columnCount()):
            w, it = d.table.cellWidget(i, c), d.table.item(i, c)
            for b in ([w] if isinstance(w, QComboBox) else w.findChildren(QComboBox) if w is not None else []):
                out.append((i, c, b.currentText(), b.currentData(), [b.itemText(k) for k in range(b.count())], b.toolTip(), b.styleSheet(), b.isEditable() and b.lineEdit().placeholderText()))
            out.append((i, c, w is not None, it.text() if it is not None else None))
    return out


def test_kept_boxes_show_what_new_ones_would(app):
    """v2.148.5: a row whose boxes need no change keeps them; after every kind of choice they must be the same as when all are made again."""
    fight = FIGHT + [seg(1600, "s1", "I attack the goblin with my longsword."), seg(1604, "s1", "17 to hit."), seg(1607, DM, "That hits."), seg(1610, "s1", "9 slashing damage."),
                     seg(1700, DM, "Make a stealth check."), seg(1704, "s2", "12 plus 7."), seg(1800, DM, "Give me a wisdom save."), seg(1804, "s1", "Fifteen.")]
    d = _dialog(fight, {}); d.show(); d._expand_all(True)
    row = lambda e, kind="roll": next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == e and x["kind"] == kind)["key"]
    def same(what):
        now = _boxes(d); d._box_of = {}; d._fill(); assert _boxes(d) == now, what
    for what, choose in (("who", lambda: d._set_who(row("e1704"), "Mira")), ("adv", lambda: d._set_adv(row("e1804"), "adv")), ("outcome", lambda: d._set_outcome(row("e1704"), "pass")),
                         ("asked for", lambda: d._set_field(row("e1804"), "check", "Perception")), ("target", lambda: d._set_combat(row("e1604"), "target", "Grik the Goblin", "")),
                         ("who back", lambda: d._set_who(row("e1704"), "Tov")), ("tick", lambda: d._set_checked([next(x for x in d.all_rows if x["key"] == row("e1804"))], True)),
                         ("ignored", lambda: d._set_outcome(row("e1504"), "ignore", ""))):
        choose(); d._rebuild(); same(what)
    from app.roll_finder_dialog import C_WHO
    i = next(i for i, x in enumerate(d.shown) if x["key"] == row("e1804")); box = d.table.cellWidget(i, C_WHO); far = d.table.cellWidget(next(i for i, x in enumerate(d.shown) if x["key"] == row("e1704")), C_WHO)
    box.setEditText("half a na"); d._rebuild(); assert d.table.cellWidget(i, C_WHO).currentText() == "Mira"   # typed and not kept: the box says what counts
    assert d.table.cellWidget(next(i for i, x in enumerate(d.shown) if x["key"] == row("e1704")), C_WHO) is far   # and an untouched row did keep its box
    d.apply_btn.setEnabled(False); d.close()


def test_corrections_waiting_for_apply_survive_the_update(app):
    """v2.148.5: a typed correction and an offered speaker were lost when the rows were worked out again (a Who, a Result, a Target)."""
    from PySide6.QtTest import QTest
    d = _dialog([seg(10, DM, "Make a stealth check."), seg(14, "s2", "12 plus 7."), seg(60, DM, "Make a stealth check."), seg(64, "s1", "9.")], {}); d.show()
    row = next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e14"); d._expand_all(True)
    d.table.setCurrentCell(next(i for i, x in enumerate(d.shown) if x["key"] == row["key"]), 0)
    line = next(r for r, s in enumerate(d.ctx_lines) if s["_edit_id"] == "e14"); d.ctx_table.item(line, 2).setText("12 plus 8.")
    d.table.setCurrentCell(d.table.currentRow(), 5); assert d._edits == {"e14": "12 plus 8."}   # another column of the same row
    d._set_who(row["key"], "Mira"); QTest.qWait(500); line = next(r for r, s in enumerate(d.ctx_lines) if s["_edit_id"] == "e14")
    assert d._edits == {"e14": "12 plus 8."} and d._speaker_edits == {"e14": "s1"} and d.apply_btn.isEnabled()
    assert d.ctx_table.item(line, 2).text() == "12 plus 8." and d.ctx_table.item(line, 1).text().endswith("(Apply)")
    d._set_who(row["key"], "Tov"); QTest.qWait(500); assert d._speaker_edits == {} and d._edits == {"e14": "12 plus 8."}   # set back: no speaker to change
    d.table.setCurrentCell(next(i for i, x in enumerate(d.shown) if x.get("edit_id") == "e64"), 0); assert d._edits == {} and not d.apply_btn.isEnabled()   # another row: dropped, as before
    d.close()


def test_the_table(app):
    from app.initiative_dialog import InitiativeDialog
    ov = {}; d = _dialog(FIGHT, ov); t = d.initiative_table(_init(d)); w = InitiativeDialog(d, t)
    assert t["ask"] == "e100" and [(r["name"], r.get("total")) for r in t["rows"]] == [("Mira", 16), ("Tov", None)]
    assert [n for _s, n, _nat in t["heard"]] == [20, 24, 12, 19]
    w.heard.setCurrentRow(3); assert "Tov" in w.give_btn.text(); w.give()
    g = w.add({"npc": True}); g["name"].setEditText("Grik the Goblin"); w._mark(g); w.heard.setCurrentRow(1); w.give()
    assert w.preview.text().startswith("Order: Grik the Goblin 24, Tov 19, Mira 16")
    d.save_initiative(t, w.values())
    assert _init(d)["who"] == "Grik 24  ·  Tov 19  ·  Mira 16"
    rows = {r["character"]: r for r in d.log_rows() if r["check_kind"] == "initiative" and r["kind"] == "roll" and r["start"] < 900}
    assert rows["Grik the Goblin"]["role"] == "DM" and rows["Tov"]["total"] == 19 and set(rows) == {"Mira", "Tov", "Grik the Goblin"}
    assert sum(f == "added" for _k, f in ov) == 2 and ov[(next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e104")["key"], "checked")] == "1"
    t = d.initiative_table(_init(d)); assert [(r["name"], r["total"], r["npc"]) for r in t["rows"]] == [("Mira", 16, False), ("Tov", 19, False), ("Grik the Goblin", 24, True)]
    now = {"ask": t["ask"], "rows": [dict(r, total=None if r["name"] == "Tov" else 25 if r["npc"] else r["total"]) for r in t["rows"]]}
    d.save_initiative(t, now); assert _init(d)["who"] == "Grik 25  ·  Mira 16" and "Tov" in _init(d)["odd"]
    d._undo_last_choice(); d._undo_last_choice(); assert not ov
    d.close()


def test_the_fights_tab_reads_the_same_numbers(app):
    from app.fight_log import initiative
    ov = {("added|1", "added"): json.dumps({"check": "Initiative", "total": 19, "who": "Tov", "lines": {"roll": "e166"}, "checked": True, "start": 166.0, "end": 168.0, "edit_id": "e166"})}
    d = _dialog(FIGHT, ov); assert _init(d)["who"] == "Tov 19  ·  Mira 16" and initiative(d.log_rows(), 100, 400, ["Mira", "Tov"]) == ([("Tov", 19), ("Mira", 16)], [])
    d._edit_row(next(x for x in d.all_rows if x["event"].get("added_key") and x["type"] == "roll")); assert d._initiative_dlg.isVisible(); d._initiative_dlg.reject(); d.close()


def test_a_familiars_number_stays_and_one_said_again_does_not_count(app):
    lines = [seg(100, DM, "Roll for initiative."), seg(104, "s1", "It's 20 for my raven."), seg(112, "s1", "Fifteen."), seg(118, "s2", "Eighteen."), seg(150, "s2", "I rolled an 18.")]
    d = _dialog(lines, {}); got = [(r["character"], r["total"]) for r in d.log_rows() if r["check_kind"] == "initiative" and r["kind"] == "roll"]
    assert got == [("Mira", 20), ("Mira", 15), ("Tov", 18)] and sum(any("two numbers for Mira" in f for f in x.get("flags") or []) for x in d.all_rows) == 2
    d.close()


def test_a_new_row_in_a_long_list_is_brought_into_view(app):
    """v2.148.4: "+ Creature or guest" with nine people there already put its row out of sight, as if nothing had happened."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from app.initiative_dialog import InitiativeDialog
    d = _dialog(FIGHT, {}); w = InitiativeDialog(d, d.initiative_table(_init(d))); w.resize(900, 560); w.show()
    plus = next(b for b in w.findChildren(QPushButton) if b.text() == "+ Creature or guest")
    for _ in range(14):
        plus.click(); QTest.qWait(120)
    new = w.rows[-1]["name"]
    QTest.qWait(500)
    assert w.scroll.verticalScrollBar().maximum() > 0 and new.visibleRegion().boundingRect().height() == new.height()
    w.close(); d.close()
