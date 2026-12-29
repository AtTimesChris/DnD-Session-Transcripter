"""v2.129: the Add / Edit roll window: a few boxes for each kind of roll, the rest under More; what made a roll be rolled again; a note
that writes itself. Made-up names only."""
import json

import pytest

from app.manual_roll import UNDER_MORE, compose_note, event_from_manual, outcome_from_numbers, said_again, type_names
from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


SEGS = [seg(10, DM, "Give me a deception check."), seg(12, "s1", "We work for the baron."), seg(18, "s1", "Oh, I have lucky."), seg(22, DM, "I'll let you have it."),
        seg(24, "s1", "Eleven."), seg(30, DM, "He does not believe a word of it.")]


def _form(d, eid, **k):
    return d._roll_form(next(s for s in d.segments if s["_edit_id"] == eid), **k)


def _save(d, f, eid, key=None, how=None):
    d._save_roll(f["dlg"].values(), next(s for s in d.segments if s["_edit_id"] == eid), key, f["existing"], f["found"], f["custom"], editing_found=how is None and key is None, opened=f["opened"], how=how)


def test_the_whole_story_of_a_roll_made_again(app):
    """The first number was never said, but it was bad; Lucky; a new number; against somebody."""
    ov = {}; d = _dialog(SEGS, ov); row = next(x for x in d.all_rows if x["type"] == "roll" and x.get("edit_id") == "e24")
    f = _form(d, "e24", edit_row=row); g = f["dlg"]
    assert "I have lucky" in g.hint.text() and not g.hint_row.isHidden() and not g.reroll_box.isChecked()   # asked, not set
    g.hint_yes.click(); assert g.again_how.currentText() == "Lucky" and g.again_line.currentData() == "e18"
    g.was[0].setCurrentIndex(g.was[0].findData("bad")); g.versus.setEditText("Grik the Goblin"); g.check_outcome.setCurrentIndex(2); g._update_preview()
    assert g.note.text() == "Mira tries to deceive Grik the Goblin: Deception check 11, fails; the first roll was not heard, but bad: rolled again with Lucky"
    g.why.setText("the DM let it count although it was called late"); _save(d, f, "e24")
    m = d._own_rows("added|1")[0]
    assert m["result"]["total"] == 11 and m["outcome"] == "fail" and "called late" in m["odd"]
    assert next(x for x in d.all_rows if x["key"] == m["scene"])["text"] == "Deception check against Grik the Goblin"
    assert sum(r.get("total") == 11 and r["kind"] in ("roll", "reroll") for r in d.log_rows()) == 1   # the number not heard is no number
    a = _form(d, "e24", key="added|1")["dlg"].values()
    assert a["rerolls"] == [{"total": None, "nat": None, "line": "", "was": "bad"}] and a["again"] == {"how": "Lucky", "line": "e18"} and a["target"] == "Grik the Goblin" and a["note_auto"]
    d.close()


def test_the_note_follows_until_you_write_it(app):
    d = _dialog(SEGS, {}); g = _form(d, "e24")["dlg"]; g.kind.setCurrentText("Attack roll"); g.who.setEditText("Mira"); g.target.setEditText("Grik"); g._update_preview()
    assert g.note.text().startswith("Mira attacks Grik"); g.damage.setText("7"); g._update_preview(); assert "7 damage" in g.note.text()
    g.note.setText("mine"); g.note.textEdited.emit("mine"); g.damage.setText("9"); g._update_preview()
    assert g.note.text() == "mine" and not g.auto_note.isChecked() and g.values()["note"] == "mine" and "note_auto" not in g.values()
    d.close()


def test_a_new_roll_opens_with_the_lines_around_it(app):
    d = _dialog(SEGS + [seg(100, DM, "Give me a stealth check."), seg(104, "s2", "ehm, twenty-two")], {}); f = _form(d, "e24"); assert f["dlg"].slot["ask"].currentData() == "e10"
    d.close()


SHOWN_AT_MOST = {"Attack roll": 11, "Spell attack": 11, "DM attack": 12, "Damage": 7, "Healing": 11, "Loot": 9, "Initiative": 7, "Saving throw": 11, "Concentration save": 11, "Death save": 8,
                 "Deception check": 9, "Passive Perception": 7}   # without the note's own three


@pytest.mark.parametrize("kind", list(SHOWN_AT_MOST))
def test_each_kind_shows_a_few_boxes_and_more_shows_the_rest(app, kind):
    from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QScrollArea
    d = _dialog(SEGS[:2] + [seg(60, "s1", "Eleven.")], {}); g = d._roll_form(d.segments[-1], fill={"check": kind, "who": "Mira"})["dlg"]; body = g.findChild(QScrollArea).widget()
    boxes = lambda: sum(1 for t in (QLineEdit, QComboBox, QCheckBox) for w in body.findChildren(t) if w.isVisibleTo(body) and not isinstance(w.parent(), QComboBox) and w.parent() is not g.note_box)
    few = boxes(); g.more_btn.setChecked(True); many = boxes(); assert few <= SHOWN_AT_MOST[kind] and many >= few, (kind, few, many)
    d.close()


FULL = {"Attack roll": dict(total=19, target="Grik", used="Rapier", outcome="pass", damage=9, damage_type="Piercing", crit=True, after="Prone", adv="adv", other_die=4, extra_from="Sneak Attack", extra_damage=4,
                            added_to={"what": "Bless", "amount": 3}, rerolls=[{"total": 3, "nat": None, "line": "e12"}], again={"how": "Heroic Inspiration", "line": "e18"}),
        "DM attack": dict(total=17, target="Grik", used="Bite", ac=15, cover="Half", shield=True, outcome="fail", damage=4, effect="down", after="Poisoned"),
        "Damage": dict(total=8, target="Grik", used="Booming Blade", damage_type="Thunder"), "Healing": dict(total=7, target="Tov", used="Cure Wounds", temp=True),
        "Loot": dict(total=73, die=100, found="a ring"), "Saving throw": dict(total=12, cause="Fireball", damage=28, damage_type="Fire", half=True, dc=15, outcome="fail", added_to={"what": "Bless", "amount": 2}, after="Prone"),
        "Concentration save": dict(total=14, cause="Bless", damage=22, dc=11, after="lost the spell"), "Death save": dict(nat=1, after="Died"), "Insight check": dict(total=9, adv="both"),
        "Stealth check": dict(total=17, target="the guard", dc=15, outcome="pass", added_to={"what": "Guidance", "amount": 4}, adv="dis", other_die=19), "Passive Perception": dict(total=14, dc=15)}


@pytest.mark.parametrize("kind", list(FULL))
def test_every_box_of_every_kind_comes_back(app, kind):
    """Saved, opened, saved again: the same."""
    a = dict(FULL[kind], check=kind, who="Mira", why="because", lines={"ask": "e10", "roll": "e24", "result": "e30"}, checked=True, start=24.0, end=26.0, edit_id="e24", text="Eleven.", named=1)
    ov = {("added|1", "added"): json.dumps(a)}; d = _dialog(SEGS, ov); f = _form(d, "e24", key="added|1"); v = f["dlg"].values()
    assert {k: v.get(k) for k in FULL[kind]} == FULL[kind] and v["why"] == "because" and v["lines"] == {k: w for k, w in a["lines"].items() if k != "ask" or kind != "Damage"}   # damage is not asked for: kept as saved
    _save(d, f, "e24", "added|1"); again = _form(d, "e24", key="added|1")["dlg"].values(); assert again == v and json.loads(ov[("added|1", "added")])["lines"] == a["lines"]
    assert all(str(w) in v["note"] for w in (a.get("used"), a.get("target"), a.get("cause"), a.get("found")) if w)
    d.close()


def test_a_natural_twenty_hits_and_temporary_hit_points_are_no_healing(app):
    assert outcome_from_numbers({"check": "Attack roll", "nat": 20}) == "pass" and outcome_from_numbers({"check": "DM attack", "nat": 1, "total": 30}) == "fail"
    assert outcome_from_numbers({"check": "DM attack", "total": 16, "ac": 15}) == "pass" and outcome_from_numbers({"check": "DM attack", "total": 16, "ac": 15, "cover": "Half"}) == "fail"
    assert "a critical hit" in compose_note({"check": "Attack roll", "who": "Mira", "nat": 20})
    d = _dialog(SEGS, {("added|1", "added"): json.dumps(dict(FULL["Healing"], check="Healing", who="Mira", lines={"roll": "e24"}, start=24.0, end=26.0, edit_id="e24"))})
    assert not [r for r in d.log_rows() if r["kind"] == "healing"]; d.close()


def test_said_again_near_the_roll():
    assert said_again(SEGS, 24)[0] == "Lucky" and said_again([seg(20, "s1", "You have bardic inspiration.")], 24) is None
    assert said_again([seg(20, DM, "Roll it again.")], 24)[0].startswith("The DM") and said_again([seg(20, "s1", "Lucky shot, that.")], 24) is None


def test_every_kind_has_its_few():
    from app.manual_roll import family, manual_check
    assert {family(manual_check(k)) for k in type_names()} <= set(UNDER_MORE)
