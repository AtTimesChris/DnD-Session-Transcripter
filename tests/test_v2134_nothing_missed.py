"""v2.134: rolls no list has, and enemies that join or leave a fight. Made-up names only."""
import pytest

from app import fight_cast as C
from app.unlisted import unlisted, why
from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("text, n", [("Next hit's a 20.", 20), ("Acrobatics plus 3, so 13.", 13), ("Four and a six.", 6), ("Nope, 9's not.", 9), ("16 plus 6.", 22), ("So 3, 3, 6.", 6), ("By the way, roll me a d6.", None), ("Okay, that hits.", None)])
def test_sounds_like_a_roll(text, n):
    what, got = why(text); assert what and got == n


@pytest.mark.parametrize("text", ["5, 10, 15, 20", "You can move 15 feet without a check.", "Plus five.", "That's a level two spell.", "Two hours? Three hours?", "You could throw a stone and see if it hits."])
def test_sounds_like_none(text):
    assert why(text)[0] == ""


def test_what_is_left_out_is_still_shown_with_its_reason():
    lines = [seg(10, "s1", "Seventeen."), seg(14, DM, "17."), seg(18, DM, "The next one is a 17 too, does it hit?"), seg(60, "s1", "I have 30 feet left."), seg(90, "s1", "Four."), seg(93, "s1", "And a six.")]
    out = unlisted(lines, {"e10"}, [(10.3, 17)]); real, other = [c for c in out if not c.get("other")], [c for c in out if c.get("other")]
    assert [(c["edit_id"], c["number"]) for c in real] == [("e18", 17), ("e90", 6)] and real[1]["text"] == "Four. / And a six."
    assert [c["edit_id"] for c in other] == ["e14", "e60"] and "already" in other[0]["why"] and "feet" in other[1]["why"]
    assert not [c for c in unlisted(lines, {"e10"}, [(10.3, 17)], {real[0]["key"]}) if c["key"] == real[0]["key"]]


FIGHT = [seg(100, DM, "Roll for initiative."), seg(104, "s1", "Sixteen."), seg(108, "s2", "Twelve."), seg(112, DM, "Okay, so it's pretty much Grik."), seg(116, DM, "And then Robin and Sam."), seg(130, "s1", "I attack Grik."), seg(133, "s1", "18 to hit."), seg(135, DM, "That hits."),
         seg(138, "s1", "Nine damage."), seg(300, DM, "There's a bog piper at the front of the boat."), seg(304, "s2", "I attack the piper."), seg(307, "s2", "19 to hit."), seg(309, DM, "That hits."), seg(311, "s2", "Eight damage."), seg(313, DM, "And he is dead."),
         seg(400, "s1", "I hit the warbler."), seg(403, "s1", "17 to hit."), seg(406, DM, "The warbler squeals."), seg(500, DM, "Roll initiative for your owl."), seg(504, "s1", "Eleven."), seg(520, "s1", "I attack the warbler."), seg(523, "s1", "15 to hit.")]


def test_same_kind_and_the_end_of_a_fight():
    assert C.same("Haragon Sniper", "Harengon Snipers 2 (left)") and not C.same("Bog Piper", "Bog Slinger")
    rows = [{"start": t, "side": "player"} for t in (110, 300, 580, 2000)]; assert C.fight_end(rows, 100) == 580


def test_one_who_comes_later_and_one_who_falls(app):
    from app.initiative_dialog import InitiativeDialog
    ov = {}; d = _dialog(FIGHT, ov); d.ctx.creature_names = lambda: ["Grik the Goblin", "Bog Piper"]; d.ctx.targets = lambda: ["Grik the Goblin", "Bog Piper"]; d.__dict__.pop("_creatures", None); d._reload()
    heads = [x for x in d.all_rows if x.get("role") == "initiative"]; assert len(heads) == 1   # the owl joins, it is no new fight
    h = heads[0]; assert h["who"].startswith("Grik the Goblin  ·  Mira 16") and "Bog Piper (joined 00:05:00)" in h["who"] and "perhaps also: Warbler" in h["odd"]
    hit = next(x for x in d.all_rows if x["type"] == "roll" and x["kind"] == "damage" and 305 < x["start"] < 320); d._set_choice(hit["key"], "target", "Bog Piper"); d._set_choice(hit["key"], "effect", "killed"); d._rebuild()
    row = next(x for x in d.all_rows if x.get("role") == "place" and x["who"] == "Bog Piper"); assert "joined later" in row["text"] and "killed at 00:05:1" in row["text"]
    h = next(x for x in d.all_rows if x.get("role") == "initiative"); t = d.initiative_table(h); w = InitiativeDialog(d, t); w._tell(); assert "Joined later: Bog Piper" in w.preview.text() and [p["name"] for p in t["perhaps"]] == ["Warbler"]
    w.add({"npc": True, "name": "Warbler", "joined": 400.0, "after": "?"}); d.save_initiative(t, w.values())
    h = next(x for x in d.all_rows if x.get("role") == "initiative"); assert "Warbler (joined 00:06:40)" in h["who"] and "perhaps" not in h["odd"] and sum(f == "added" for _k, f in ov) == 0
    w.close(); d.close()
