"""v2.61: attack folders, the target guessed from what was said before, the damage explained, each of the DM's rolls
in a contest with its own Adv / Dis and creature, playing a folder, several rows at once. Made-up names only."""
import pytest

from app.context_clues import attack_result_lines, explain_damage, name_in, target_from_context

DM = "s0"


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def segs(lines, step=4.0):
    return [{"_edit_id": f"l{i}", "start": 10.0 + i * step, "end": 12.0 + i * step, "speaker_id": s, "text": t}
            for i, (s, t) in enumerate(lines)]


def _dialog(lines, overrides=None, plays=None, targets=("Grik the Goblin", "Kobold Sniper"), step=4.0):
    from app.roll_finder import find_rolls, find_damage_taken
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    overrides = {} if overrides is None else overrides
    sg = segs(lines, step)
    ctx = RollContext(
        data=lambda: {"events": find_rolls(sg, dm={DM}), "segments": sg, "taken": find_damage_taken(sg, ["Mira"])},
        who=lambda sid: {"s0": "Pat", "s1": "Robin", "s2": "Sam"}.get(sid, sid),
        role=lambda sid: "DM" if sid == DM else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == DM else ({"s1": "Mira", "s2": "Tov"}.get(sid, ""), {}, ""),
        sheet_for=lambda c: ({}, ""), people=lambda: ["Mira", "Tov"], targets=lambda: list(targets),
        speakers=lambda: [("s0", "Pat"), ("s1", "Robin"), ("s2", "Sam")],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    d = RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")
    if plays is not None:
        d.play = lambda a, b: plays.append((a, b))
    return d


ATTACK = [(DM, "Robin, you run up and get over to Grik."), ("s1", "I swing my axe at him."), ("s1", "That's a 19 to hit."),
          (DM, "That'll hit."), ("s1", "2d6 plus 3."), ("s1", "That's 11 damage."), (DM, "And he's down, he drops.")]


def _head(d):
    return next(x for x in d.all_rows if x.get("attack"))


def test_an_attack_is_a_folder_with_its_roll_damage_and_what_came_of_it(app):
    d = _dialog(ATTACK)
    h = _head(d)
    kids = d._children[h["key"]]
    roles = [k.get("role") or k["kind"] for k in kids]
    assert "roll" in roles and "damage" in roles and "result" in roles
    assert h["main_key"] in {k["key"] for k in kids}
    assert h["read"].splitlines() == ["1d20 19", "damage 11"]
    assert all(r["kind"] != "line" for r in d.log_rows())   # a folder's own lines are never counted
    assert h["key"] not in d._parent and h["key"] in d._children
    d.close()


def test_the_target_is_guessed_from_what_was_said_before_and_set_once_on_the_folder(app):
    ov = {}
    d = _dialog(ATTACK, ov)
    h = _head(d)
    assert h["folder_vs_suggest"] == "Grik the Goblin" and "Grik the Goblin?" in h["text"]
    assert any(k.get("role") == "target" for k in d._children[h["key"]])
    assert not any(r.get("vs") for r in d.log_rows())   # a guess is not counted until chosen
    d._set_folder_target(h, "Grik the Goblin")
    assert {r.get("vs") for r in d.log_rows() if r["kind"] in ("attack", "damage")} == {"Grik the Goblin"}
    d.close()


def test_a_closed_folder_plays_all_of_it_and_an_open_one_plays_its_roll(app):
    plays = []
    d = _dialog(ATTACK, plays=plays)
    h = _head(d)
    i = d.shown.index(h)
    d._play_row_audio(i)
    kids = d._children[h["key"]]
    assert plays[-1] == (min([h["start"]] + [k["start"] for k in kids]), max([h["end"]] + [k["end"] for k in kids]))
    d._expanded.add(h["key"]); d._apply_groups()
    d._play_row_audio(i)
    main = next(k for k in kids if k["key"] == h["main_key"])
    assert plays[-1] == (main["start"], main["end"])
    d.close()


def test_the_dms_attack_folder_holds_the_damage_taken(app):
    lines = [(DM, "The sniper shoots at you, Robin."), (DM, "That's going to be an 18."), ("s1", "That hits."),
             (DM, "You take 6 piercing damage."), (DM, "Right, who's next?")]
    d = _dialog(lines)
    h = _head(d)
    kinds = [k["type"] for k in d._children[h["key"]]]
    assert "taken" in kinds and h["read"].splitlines()[0] == "1d20 18"
    assert h["folder_vs_suggest"] == "Kobold Sniper"   # "the sniper" said by the DM before the number
    d.close()


CONTEST = [("s1", "Stealth check"), (DM, "Stealth check to sneak in? Okay."), (DM, "So, the first guard rolling aginst you."),
           (DM, "Max roll of a 12."), (DM, "Second one rolled a 20, max roll of 14."), ("s1", "17 plus 7?"), (DM, "Yeah, you're in.")]


def test_each_dm_roll_in_a_contest_has_its_own_adv_dis_and_creature(app):
    ov = {}
    d = _dialog(CONTEST, ov)
    against = [x for x in d.all_rows if x.get("against_row")]
    assert len(against) == 2
    head = next(x for x in d.all_rows if x.get("role") == "check" and not x.get("attack"))
    assert head["read"].splitlines()[1] == "12 & 14" and head.get("centre_read")   # no "v" and no "(dis)"
    d._set_against_adv(against[1]["key"], "adv")   # only the second guard had advantage: the 20 of its two numbers
    against = [x for x in d.all_rows if x.get("against_row")]
    assert against[0]["adv"] == "" and against[1]["adv"] == "adv"
    head = next(x for x in d.all_rows if x.get("role") == "check" and not x.get("attack"))
    assert head["read"].splitlines()[1] == "12 & 20"
    d._set_combat(against[1]["key"], "target", "Guard 2", "")
    assert [x["vs"] for x in d.all_rows if x.get("against_row")] == ["", "Guard 2"]
    d.close()


def test_several_rows_at_once(app, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    ov = {}
    d = _dialog(ATTACK + [("s2", "I attack too, 18 to hit."), (DM, "Hits.")], ov, step=10.0)
    heads = [x for x in d.shown if x.get("attack")]
    assert len(heads) == 2
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Grik the Goblin", True))
    d._bulk(heads, "target")
    rows = d.log_rows()
    assert {r.get("vs") for r in rows if r["kind"] in ("attack", "damage")} == {"Grik the Goblin"}
    heads = [x for x in d.shown if x.get("attack")]
    d._bulk(heads, "checked")
    assert all(x.get("checked") for x in d.all_rows if x.get("attack"))
    d.close()


# ---- Qt-free clues ----------------------------------------------------------------------------------------------------

def test_a_one_word_name_needs_a_capital_or_the():
    names = {"Order": "Order Twelve", "Sniper": "Kobold Sniper", "Bramwick": "Bramwick Tallcoat"}
    assert name_in("Back to the top of the turn order and then", names) == ""
    assert name_in("Let me see, who's the sniper shooting at?", names) == "Kobold Sniper"
    assert name_in("and you get over to Bramwik.", names) == "Bramwick Tallcoat"   # a close spelling, written as a name
    assert name_in("which one is it", {"Wetch": "Sir Wetch"}) == ""


def test_target_from_context_takes_the_last_name_before_the_number():
    sg = segs([(DM, "Grik stands by the door."), ("s1", "I go for the sniper instead."), ("s1", "17 to hit")])
    name, line = target_from_context(sg, 18.0, {"Grik": "Grik the Goblin", "Sniper": "Kobold Sniper"}, {"s1"}, {DM})
    assert name == "Kobold Sniper" and line["_edit_id"] == "l1"


def test_damage_explained_from_the_sheet():
    info = {"damage": [{"name": "Shortsword", "dice": "1d6", "bonus": 3}, {"name": "Shortbow", "dice": "1d6", "bonus": 3}],
            "extra": [{"name": "Sneak Attack", "dice": "2d6"}]}
    text, flags = explain_damage([{"kind": "damage", "dice": [(1, 6), (2, 6)], "bonus": 3, "total": None},
                                  {"kind": "damage", "faces": [5, 4, 2], "total": 11}], info)
    assert "1d6 Shortsword / Shortbow" in text and "2d6 Sneak Attack" in text and "shown 5 + 4 + 2 = 11" in text
    assert flags and "without the + 3" in flags[0]   # 11 said = the dice alone: the bonus left out?
    text, flags = explain_damage([{"kind": "damage", "dice": [(3, 6)], "bonus": None, "total": None},
                                  {"kind": "damage", "faces": [6, 6, 3], "total": 20}], info)
    assert "Sneak Attack? (sheet 2d6)" in text and flags and "add up to 15" in flags[0]
    text, _f = explain_damage([{"kind": "damage", "dice": [(1, 8)], "total": None}], info, "I booming blade him")
    assert "Booming Blade" in text


def test_what_came_of_an_attack():
    sg = segs([(DM, "Okay."), (DM, "And he's down."), (DM, "Next up.")])
    word, lines = attack_result_lines(sg, {DM}, 13.0)
    assert word == "down" and lines[0]["_edit_id"] == "l1"
