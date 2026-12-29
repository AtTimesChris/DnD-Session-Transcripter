"""v2.132: ties in initiative by Dexterity, damage at 0 hit points as two failed death saves (this table's rule), resistance and the like
from the books. Made-up names only."""
import json

import pytest

from app import initiative as I
from app.death_saves import death_saves
from app.manual_roll import compose_note, damage_taken
from app.stat_blocks import creature
from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


BOOK = """# Bog Imp
A long tale.
>## Bog Imp
>- **Armor Class** 13
>- **Hit Points** 9 (2d8)
>___
>|STR|DEX|CON|INT|WIS|CHA|
>|:---:|:---:|:---:|:---:|:---:|:---:|
>|10 (+0)|17 (+3)|11 (+0)|10 (+0)|13 (+1)|10 (+0)|
>___
>- **Damage Resistances** Cold; Bludgeoning, Piercing, and Slashing from nonmagical attacks
>- **Damage Vulnerabilities** Fire
>- **Immunities** Poison; Charmed, Poisoned

### Actions
# Mud Hag
>- **Armor Class** 11
"""


def test_a_creature_from_the_books():
    c = creature([("Other", "nothing"), ("Bog Tales", BOOK)], "bog imp 2")
    assert c == {"book": "Bog Tales", "dex": 3, "resists": ["Cold"], "vulnerable": ["Fire"], "immune": ["Poison"]}   # a weapon may be magical: not said
    assert creature([("Bog Tales", BOOK)], "Mud Hag")["dex"] is None and creature([("Bog Tales", BOOK)], "Nobody") is None


def _row(who, n, first=False):
    return {"character": who, "result": {"total": n}, "goes_first": first}


def test_ties():
    dex = {"Mira": 3, "Tov": 1, "Oda": 3}.get
    got = I.in_order([_row("Tov", 17), _row("Mira", 17), _row("Kit", 20)], dex=dex)
    assert [I.name_of(x) for x, _w in got] == ["Kit", "Mira", "Tov"] and got[0][1] == "" and got[1][1] == "DEX Mira +3, Tov +1"
    assert I.order([_row("Tov", 17, True), _row("Mira", 17)], dex=dex)[0][0] == "Tov"
    same = I.in_order([_row("Mira", 17), _row("Oda", 17)], dex=dex, called={"Oda": 5.0, "Mira": 9.0}.get)
    assert I.name_of(same[0][0]) == "Oda" and "order called at the table" in same[0][1]
    assert "not decided" in I.in_order([_row("Mira", 17), _row("Oda", 17)], dex=dex)[0][1]


def test_talk_of_initiative_is_no_call():
    for t in ("I only roll good for initiative, never to hit.", "This happens on initiative order 20.", "Next time you annoy me, I'm rolling initiative."):
        assert I.is_talk(t) and not I.is_call(t)
    assert I.is_call("Everyone roll initiative.")


FIGHT = [seg(100, DM, "Roll for initiative."), seg(104, "s1", "Seventeen."), seg(108, "s2", "17."), seg(115, DM, "Okay, so Sam goes, and then Robin.")]


def _with(d, **sheets):
    d.ctx.sheet_for = lambda c: ({"modifiers": {"DEX": sheets[c]}} if c in sheets else {}, "")
    d.ctx.creature = lambda n: creature([("Bog Tales", BOOK)], n); d._reload(); return next(x for x in d.all_rows if x.get("role") == "initiative")


def test_the_folder_the_fights_tab_and_the_table_agree_on_a_tie(app):
    from app.fight_log import initiative
    from app.initiative_dialog import InitiativeDialog
    ov = {}; d = _dialog(FIGHT, ov); h = _with(d, Mira=1, Tov=4); assert h["who"] == "Tov 17  ·  Mira 17" and "DEX Tov +4, Mira +1" in h["odd"]
    h = _with(d, Mira=2, Tov=2); assert h["who"].startswith("Tov 17") and "order called" in h["odd"]   # the DM names Sam (Tov) first
    t = d.initiative_table(h); w = InitiativeDialog(d, t); w.show(); w._tell(); mira = next(r for r in w.rows if r["name"].currentText() == "Mira"); assert not mira["first"].isHidden()
    mira["first"].setChecked(True); assert w.preview.text().startswith("Order: Mira 17, Tov 17"); d.save_initiative(t, w.values())
    h = next(x for x in d.all_rows if x.get("role") == "initiative"); assert h["who"].startswith("Mira 17") and "you put it first" in h["odd"]
    assert initiative(d.log_rows(), 100, 400, ["Mira", "Tov"])[0] == [("Mira", 17), ("Tov", 17)]
    assert next(r for r in d.initiative_table(h)["rows"] if r["name"] == "Mira")["first"]; w.close(); d.close()


def test_a_bonus_said_alone_is_no_number_to_give():
    assert [n for _s, n, _nat in I.heard([seg(10, "s1", "Plus 5."), seg(12, "s1", "My Dex is plus 3."), seg(14, "s1", "Fourteen.")], 0, 50)] == [14]


def test_a_hit_at_0_hit_points_that_you_marked_counts_at_once():
    down = {"kind": "taken", "start": 100.0, "target": "Mira", "amount": 14, "effect": "down"}
    hit = lambda t: {"kind": "dm_damage", "start": t, "character": "Mira", "damage": 6, "while_down": True}
    f = death_saves([down, hit(150.0)])[0]; assert (f["failures"], f["hits"], f["ended"]) == (2, [150.0], "")
    f = death_saves([down, hit(150.0), hit(200.0)])[0]; assert f["failures"] >= 3 and f["ended"] == "died"
    f = death_saves([hit(150.0)])[0]; assert f["who"] == "Mira" and f["failures"] == 2   # going down was never marked


def test_the_window_tells_somebody_is_down(app):
    segs = [seg(10, DM, "It bites you for 14."), seg(60, DM, "It swings at you again, that's a 19."), seg(64, DM, "Six damage."), seg(90, "s1", "Death save, twelve.")]
    mk = lambda eid, t, **k: json.dumps(dict({"who": "Mira", "lines": {"roll": eid}, "checked": True, "start": float(t), "end": t + 2.0, "edit_id": eid, "named": 1}, **k))
    ov = {("added|1", "added"): mk("e10", 10, check="DM attack", total=18, damage=14, effect="down", outcome="pass"), ("added|2", "added"): mk("e60", 60, check="DM attack", total=19, damage=6, outcome="pass")}
    d = _dialog(segs, ov); g = d._roll_form(d.segments[1], key="added|2")["dlg"]
    assert not g.while_down.isHidden() and "so far" in g.while_down.text(); g.while_down.setChecked(True)
    d._save_roll(g.values(), d.segments[1], "added|2", d._added["added|2"], None, [], opened={"check": "DM attack"})
    f = death_saves(d.log_rows())[0]; assert (f["failures"], len(f["hits"])) == (2, 1)
    g = d._roll_form(d.segments[3], fill={"check": "Death save", "who": "Mira"})["dlg"]; assert "Before this one: 0 passed, 2 failed (2 from damage while down)" in g.death_text.text()
    d.close()


@pytest.mark.parametrize("how, n", [("", 9), ("half", 4), ("double", 18), ("none", 0)])
def test_resistance_only_when_you_say_so(app, how, n):
    a = {"check": "Attack roll", "who": "Mira", "target": "Bog Imp", "total": 18, "outcome": "pass", "damage": 9, "damage_type": "Cold", "taken_as": how, "lines": {"roll": "e14"}, "start": 14.0, "end": 16.0, "edit_id": "e14", "named": 1}
    assert damage_taken(a) == n and damage_taken({"check": "Damage", "total": 9, "taken_as": how}) == n
    ov = {("added|1", "added"): json.dumps(a)}; d = _dialog([seg(10, DM, "Go on."), seg(14, "s1", "18, for 9.")], ov); d.ctx.creature = lambda c: creature([("Bog Tales", BOOK)], c)
    assert sum(r["damage"] for r in d.log_rows() if r["kind"] == "damage" and r["damage"] is not None) == n
    g = d._roll_form(d.segments[1], key="added|1")["dlg"]; assert "resists cold (Bog Tales)" in g.book_hint.text() and g.values()["damage"] == 9 and (g.values().get("taken_as") or "") == how
    g.damage_type.setEditText("Acid"); g._show_fields(); assert g.book_hint.isHidden()
    assert ("resistance to 4" in compose_note(a)) == (how == "half"); d.close()


def test_a_row_taken_out_goes_back_and_a_merged_one_still_opens_your_roll(app):
    import test_v2127_lost_edits as L
    ov = {}; d, old = L._replaced(ov); x = lambda: next(y for y in d.all_rows if y["key"] == old)
    d._bulk([x()], "ungroup"); assert old not in d._grouped(d.all_rows)[1]
    d._bulk([x()], "back"); assert old in d._grouped(d.all_rows)[1]
    d.merge_rolls(d._own_rows("added|1")[0], x()); assert d._own_key(x()) == "added|1" and old in d._grouped(d.all_rows)[1]
    d.close()
