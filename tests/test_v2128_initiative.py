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
    assert w.scroll.verticalScrollBar().maximum() > 0 and new.visibleRegion().boundingRect().height() == new.height()
    w.close(); d.close()
