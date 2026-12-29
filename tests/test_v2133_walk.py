"""v2.133: the enemies' places in the initiative, from the order the DM calls; going through the rolls one at a time. Made-up names only."""
import json

import pytest

from app import turn_order as T
from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


FIGHT = [seg(100, DM, "Roll for initiative."), seg(104, "s1", "Sixteen."), seg(108, "s2", "Twelve."), seg(112, DM, "Okay, so it's pretty much Grik."), seg(116, DM, "And then Robin."), seg(120, "s2", "And me, Tov."),
         seg(124, DM, "And the slingers."), seg(130, DM, "He swings at you."), seg(400, DM, "Slinger two shoots."), seg(420, DM, "The slinger triangle hops back."), seg(3000, DM, "Give me a stealth check."), seg(3004, "s1", "Fifteen.")]
NAMES = ["Grik the Goblin", "Bog Slinger", "Star Lord"]


def _with(d):
    d.ctx.creature_names = lambda: NAMES; d.__dict__.pop("_creatures", None); d._reload(); return next(x for x in d.all_rows if x.get("role") == "initiative")


def test_the_order_called():
    ways = T.ways(NAMES); assert ways["slingers"] == ("Bog Slinger", True) and ways["grik"] == ("Grik the Goblin", False) and "lord" not in ways
    got = T.rundown(FIGHT, 108, {"Mira": ["Mira", "Robin"], "Tov": ["Tov", "Sam"]}, ways, lambda s: s == DM)
    assert [(x["name"], x["group"]) for x in got] == [("Grik the Goblin", False), ("Mira", False), ("Tov", False), ("Bog Slinger", True)]
    p = T.places(got, ["Mira", "Tov"]); assert [(x["name"], x["after"]) for x in p] == [("Grik the Goblin", ""), ("Bog Slinger", "Tov")] and T.woven(["Mira", "Tov"], p) == ["Grik the Goblin", "Mira", "Tov", "Bog Slinger"]
    assert T.rundown(FIGHT[:3] + FIGHT[7:], 108, {"Mira": ["Mira"]}, ways, lambda s: s == DM) == []   # nobody was called
    assert T.members(FIGHT, 100, 2000, "Bog Slinger", ["Bog Slinger 3", "Grik"]) == {"slinger 2": 400.0, "slinger triangle": 420.0, "Bog Slinger 3": None} or list(T.members(FIGHT, 100, 2000, "Bog Slinger")) == ["Slinger 2", "Slinger triangle"]


def test_enemies_stand_in_the_folder_and_yours_win(app):
    from app.initiative_dialog import InitiativeDialog
    ov = {}; d = _dialog(FIGHT, ov); h = _with(d); assert h["who"] == "Grik the Goblin  ·  Mira 16  ·  Tov 12  ·  Bog Slinger (group)"
    rows = [x for x in d.all_rows if x.get("role") == "place"]; assert rows[0]["text"] == "first" and rows[1]["text"] == "after Tov, as a group" and "Slinger 2 (00:06:40)" in rows[1]["odd"] and "Slinger triangle" in rows[1]["odd"]
    assert "Bog Slinger" in d._target_names and "Slinger 2" in d._target_names and not ov
    t = d.initiative_table(h); w = InitiativeDialog(d, t); w.show(); w._tell(); assert w.preview.text().startswith("Order: Grik the Goblin, Mira 16, Tov 12, Bog Slinger")
    a = next(r for r in w.rows if r["name"].currentText() == "Bog Slinger"); assert not a["after"].isHidden(); a["want"] = "Mira"; w._tell(); d.save_initiative(t, w.values())
    h = next(x for x in d.all_rows if x.get("role") == "initiative"); assert h["who"] == "Grik the Goblin  ·  Mira 16  ·  Bog Slinger (group)  ·  Tov 12" and "set by you" in next(x for x in d.all_rows if x.get("role") == "place")["odd"]
    assert sum(r["check_kind"] == "initiative" and r["kind"] == "roll" for r in d.log_rows() if r["kind"] == "roll") == 2   # a place is no roll
    t = d.initiative_table(h); d.save_initiative(t, {"ask": t["ask"], "rows": [r | {"after": None} if r.get("npc") else r for r in ({"total": None, "nat": None, "adv": "", "line": "", **q} for q in t["rows"])]})
    assert next(x for x in d.all_rows if x.get("role") == "initiative")["who"] == "Mira 16  ·  Tov 12"   # taken out: not read again
    w.close(); d.close()


def test_one_enemy_in_small_letters():
    got = T.rundown([seg(10, DM, "Then the ogre, then Robin."), seg(14, DM, "An ogre could do that.")], 9, {"Mira": ["Robin"]}, T.ways(["Ogre"])); assert [x["name"] for x in got] == ["Ogre", "Mira"]


def test_the_order_is_read_when_one_number_was_not_found(app):
    d = _dialog([FIGHT[0], FIGHT[1], seg(150, "s2", "I got 14."), *(dict(s, start=s["start"] + 56, end=s["end"] + 56) for s in FIGHT[3:7])], {}); assert _with(d)["who"].startswith("Grik the Goblin  ·  Mira 16"); d.close()


def test_going_through_the_rolls(app, monkeypatch):
    ov = {}; d = _dialog(FIGHT, ov); _with(d); heard = []; d.play = lambda a, b: heard.append((a, b)); w = d.go_through(); app.processEvents()
    assert w.title.text().startswith("00:01:40  Initiative: Grik") and heard and "Roll for initiative" in w.lines.toPlainText()
    w.right(); assert next(x for x in d.all_rows if x.get("role") == "initiative")["checked"]
    first = w.now["key"]; w.skip(); assert w.now is None or w.now["key"] != first
    while w.now and "cand" in w.now: w.not_a_roll()
    assert "Stealth check 15" in w.title.text(); w.fix(); g = d._add_dlg; assert g.isVisible(); g.versus.setEditText("the guard"); g.accept(); app.processEvents(); app.processEvents()
    x = next(x for x in d.all_rows if x["type"] == "roll" and x["check"] == ("skill", "Stealth")); assert x["checked"] and x["event"]["versus"] == "the guard"
    w.back(); assert w.now["key"].startswith("scene|"); w.no_roll("a joke or talk, not a real roll"); x = next(y for y in d.all_rows if y["key"] == x["key"]); assert x["outcome"] == "ignore"
    n = len(ov); w.undo(); assert len(ov) != n or next(y for y in d.all_rows if y["key"] == x["key"])["outcome"] != "ignore"
    w.close(); d.close()


def test_damage_taken_is_not_asked_about_as_damage_dealt(app):
    from app.walk_dialog import entries
    d = _dialog([seg(10, DM, "Mira, you take 13 points of fire damage?"), seg(14, "s1", "Ouch.")], {}); left = [e for e in entries(d) if "row" in e]
    assert [e["row"]["type"] for e in left] == ["taken"] and "Mira takes 13 damage" in d.told(left[0]["row"])
    d.close()
