"""v2.127: an edited roll keeps what you set, wherever you set it and whichever row Edit is opened from. Made-up names only."""
import json

import pytest

from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


SEGS = [seg(10, DM, "Give me a deception check."), seg(14, "s1", "I tell him we work for the baron."), seg(20, "s1", "Oh, I have lucky."),
        seg(24, "s2", "Eleven."), seg(30, DM, "He does not believe a word of it."), seg(200, DM, "Give me a stealth check."), seg(204, "s1", "Fifteen.")]


def _line(d, eid):
    return next(s for s in d.segments if s["_edit_id"] == eid)


def _save(d, f, seg_, key=None, editing=False):
    d._save_roll(f["dlg"].values(), seg_, key, f["existing"], f["found"], f["custom"], editing_found=editing, opened=f["opened"])


def _replaced(ov):
    """The finder's roll edited with a re-roll, so it becomes a roll of your own."""
    d = _dialog(SEGS, ov)
    row = next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e24")
    f = d._roll_form(_line(d, "e24"), edit_row=row); g = f["dlg"]
    g.who.setEditText("Mira"); g.reroll_box.setChecked(True); g.rerolls[0][0].setText("11"); g._select(g.rerolls[0][2], "e20")
    g.check_outcome.setCurrentIndex(g.check_outcome.findData("fail")); g._select(g.slot["result"], "e30")
    _save(d, f, _line(d, "e24"), editing=True)
    return d, row["key"]


def _main(d, key="added|1"):
    return d._own_rows(key)[0]


def test_edit_on_the_row_that_was_replaced_opens_your_roll(app):
    ov = {}; d, old = _replaced(ov)
    was = next(x for x in d.all_rows if x["key"] == old)
    assert was["outcome"] == "ignore" and d._own_key(was) == "added|1"
    a = d._roll_form(_line(d, "e24"), key=d._own_key(was))["dlg"].values()
    assert a["who"] == "Mira" and a["outcome"] == "fail" and a["lines"]["result"] == "e30" and a["rerolls"][0]["line"] == "e20"
    d.close()


def test_a_roll_replaced_before_this_version_is_found_by_its_line(app):
    ov = {}; d, old = _replaced(ov); d.close()
    a = json.loads(ov[("added|1", "added")]); a.pop("instead_of"); a.pop("named"); ov[("added|1", "added")] = json.dumps(a)
    d = _dialog(SEGS, ov)
    assert d._own_key(next(x for x in d.all_rows if x["key"] == old)) == "added|1"
    d.close()


def test_one_roll_one_folder_headed_by_the_number_that_counts(app):
    ov = {}; d, old = _replaced(ov)
    _rows, parent, _c = d._grouped(d.all_rows)
    m = _main(d); head = m["scene"]
    assert parent[old] == head and all(parent[x["key"]] == head for x in d._own_rows("added|1"))
    h = next(x for x in d.all_rows if x["key"] == head)
    assert h["main_key"] == m["key"] and h["outcome_text"] == "Fail" and not m["repeat"]   # it counts, though the other die was 11 too
    assert sum(1 for r in d.log_rows() if r["kind"] == "roll" and r.get("total") == 11 and r["outcome"] == "fail") == 1
    d.close()


def test_a_choice_in_the_list_shows_in_the_window_and_the_window_wins_after(app):
    ov = {}; d, _old = _replaced(ov)
    d._set_who(_main(d)["key"], "Tov"); d._rebuild()
    f = d._roll_form(_line(d, "e24"), key="added|1")
    assert f["dlg"].who.currentText() == "Tov"
    f["dlg"].who.setEditText("Mira"); _save(d, f, _line(d, "e24"), "added|1")
    assert _main(d)["character"] == "Mira"
    d.close()


def test_a_ticked_roll_can_still_be_edited(app):
    ov = {}; d, _old = _replaced(ov)
    d._set_checked(d._own_rows("added|1"), True)
    f = d._roll_form(_line(d, "e24"), key="added|1"); g = f["dlg"]
    g.check_outcome.setCurrentIndex(g.check_outcome.findData("pass")); _save(d, f, _line(d, "e24"), "added|1")
    assert _main(d)["outcome"] == "pass"
    d.close()


def test_another_ask_or_kind_keeps_the_choices(app):
    ov = {}; d, _old = _replaced(ov)
    d._set_field(_main(d)["key"], "effect", "down"); d._set_choice(_main(d)["scene"], "group_under", "somewhere")
    f = d._roll_form(_line(d, "e24"), key="added|1"); g = f["dlg"]
    g.kind.setEditText("Persuasion check"); g._select(g.slot["ask"], "e14"); _save(d, f, _line(d, "e24"), "added|1")
    m = _main(d)
    assert d.overrides.get((m["scene"], "group_under")) == "somewhere"
    assert d._roll_form(_line(d, "e24"), key="added|1")["opened"]["lines"]["ask"] == "e14"
    d.close()


def test_choices_kept_under_the_older_names_are_read_and_then_move(app):
    """Before v2.127 a row was called after its time and kind."""
    a = {"check": "Stealth check", "total": 15, "who": "Mira", "lines": {"ask": "e200", "roll": "e204"}, "checked": True, "start": 204.0,
         "end": 206.0, "edit_id": "e204", "text": "Fifteen."}
    old = "200.3|skill|Stealth|0"
    ov = {("added|1", "added"): json.dumps(a), (old, "who"): "Tov", (f"scene|{old}", "group_under"): "-", ("line:e24|0", "group_under"): f"scene|{old}"}
    d = _dialog(SEGS, ov)
    m = _main(d)
    assert m["key"] == "added|1|0" and m["character"] == "Tov" and d.overrides[("scene|added|1|0", "group_under")] == "-"
    assert d.overrides[("line:e24|0", "group_under")] == "scene|added|1|0"
    before = dict(ov)
    f = d._roll_form(_line(d, "e204"), key="added|1")
    assert ov == before   # opening writes nothing
    assert f["dlg"].who.currentText() == "Tov"; _save(d, f, _line(d, "e204"), "added|1")
    assert _main(d)["character"] == "Tov" and ov[("scene|added|1|0", "group_under")] == "-" and not any(old in k for k, _f in ov)
    d.close()


def test_a_name_or_line_with_no_number_is_kept(app):
    ov = {}; d, _old = _replaced(ov)
    f = d._roll_form(_line(d, "e24"), key="added|1"); g = f["dlg"]
    g.their_rolls.setChecked(True); g.against[0][2].setEditText("Grik the Goblin"); g.rerolls[0][0].setText("")
    _save(d, f, _line(d, "e24"), "added|1")
    a = d._roll_form(_line(d, "e24"), key="added|1")["dlg"].values()
    assert a["against"][0]["by"] == "Grik the Goblin" and a["rerolls"] == [{"total": None, "nat": None, "line": "e20"}]
    d.close()


def test_a_box_emptied_on_the_finders_row_is_emptied(app):
    ov = {}; d = _dialog(SEGS, ov)
    row = lambda: next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e204")
    f = d._roll_form(_line(d, "e204"), edit_row=row()); f["dlg"].auto_note.setChecked(False); f["dlg"].note.setText("behind the barrels"); _save(d, f, _line(d, "e204"), editing=True)
    assert ov[(row()["key0"], "note")] == "behind the barrels"
    f = d._roll_form(_line(d, "e204"), edit_row=row()); f["dlg"].note.setText(""); _save(d, f, _line(d, "e204"), editing=True)
    assert (row()["key0"], "note") not in ov
    d.close()


def test_edit_twice_is_one_window(app):
    ov = {}; d, old = _replaced(ov)
    from app.roll_finder_dialog import AddRollDialog
    d._edit_row(_main(d)); d._edit_row(next(x for x in d.all_rows if x["key"] == old))
    assert sum(w.isVisible() for w in d.findChildren(AddRollDialog)) == 1
    d._add_dlg.reject(); d.close()


def test_the_tick_comes_off_and_undo_gives_all_back(app):
    ov = {}; d, _old = _replaced(ov)
    d._set_checked(d._with_rows_under(next(x for x in d.all_rows if x["key"] == _main(d)["scene"])), False)
    assert not any(x.get("checked") for x in d._own_rows("added|1"))
    before = dict(ov); d._drop_added("added|1")
    assert not any("added|1" in k for k, _f in ov)
    d._undo_last_choice(); assert ov == before
    d.close()


def test_what_the_window_has_no_box_for_stays(app):
    a = {"check": "Healing", "total": 15, "who": "Mira", "target": "Tov", "cause": "a potion", "lines": {"ask": "e200", "roll": "e204", "intent": "e14"},
         "checked": True, "start": 204.0, "end": 206.0, "edit_id": "e204", "text": "Fifteen."}
    ov = {("added|1", "added"): json.dumps(a)}; d = _dialog(SEGS, ov)
    f = d._roll_form(_line(d, "e204"), key="added|1"); f["dlg"].number.setText("16"); _save(d, f, _line(d, "e204"), "added|1")
    now = json.loads(ov[("added|1", "added")]); assert now["cause"] == "a potion" and now["lines"]["intent"] == "e14" and now["total"] == 16
    d.close()
