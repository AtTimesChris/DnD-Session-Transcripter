"""v2.53: combat in the roll finder: Target / by, Killed it / Went down / Died, the summaries' kills and falls, and a
damage roll's rows folded under it. Made-up names only."""
import pytest
from PySide6.QtWidgets import QApplication

from app.roll_finder import combat_effect, combat_log, contributions, fight_span, session_stats

FIGHT = [("s0", "Roll initiative."), ("s1", "17."), ("s1", "I swing at Grik with my axe."), ("s1", "That's a 19 to hit."),
         ("s0", "That hits."), ("s1", "2d6 plus 3."), ("s1", "That's 11 damage."), ("s0", "That kills it, he drops dead."),
         ("s0", "The ogre swings at you."), ("s0", "That's a 22."), ("s0", "It's going to be 15 damage."), ("s0", "You go down.")]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_combat_effect_phrases():
    assert combat_effect("Yeah, that kills it.", "player") == "killed"
    assert combat_effect("He's dead, well done.", "player") == "killed"
    assert combat_effect("That hits for six.", "player") is None
    assert combat_effect("You go down, make death saves.", "dm") == "down"
    assert combat_effect("That's your third failed death save. You die.", "dm") == "died"
    assert combat_effect("Yeah, that kills it.", "dm") is None          # a player's side only


def test_fight_span_between_initiatives():
    ev = [{"start": 10, "check": ("initiative", None)}, {"start": 40, "check": ("attack", None)},
          {"start": 2000, "check": ("attack", None)}, {"start": 3000, "check": ("initiative", None)},
          {"start": 3050, "check": ("attack", None)}]
    assert fight_span(ev, 40) == (10, 40)          # the attack at 2000 s is after a quiet stretch: another fight
    assert fight_span(ev, 3050) == (3000, 3050)


def test_kills_downs_deaths_in_the_stats_and_combat_log():
    rows = [{"kind": "damage", "start": 34, "character": "Mira", "damage": 11, "vs": "Grik", "effect": "killed"},
            {"kind": "damage_repeat", "start": 36, "character": "Mira", "damage": 11, "vs": "Grik"},
            {"kind": "dm_damage", "start": 50, "character": "Mira", "damage": 15, "vs": "Ogre", "effect": "down"},
            {"kind": "taken", "start": 90, "target": "Tov", "amount": 9, "vs": "Ogre", "effect": "died"},
            {"kind": "ignored", "start": 95, "character": "Mira", "effect": "killed"}]          # ignored: never counted
    stats = session_stats(rows)
    assert stats["Mira"]["kills"] == 1 and stats["Mira"]["downs"] == 1 and stats["Mira"]["damage_dealt"] == 11
    assert stats["Tov"]["deaths"] == 1 and stats["Tov"]["damage_taken"] == 9
    assert contributions({"kind": "damage", "character": "Mira", "damage": 4}) == [("Mira", "damage_dealt", 4)]   # no effect: as before
    log = combat_log(rows)
    assert [(k["killer"], k["target"]) for k in log["kills"]] == [("Mira", "Grik")]
    assert [(f["who"], f["what"], f["cause"]) for f in log["falls"]] == [("Mira", "down", "Ogre"), ("Tov", "died", "Ogre")]
    assert log["damage_by_target"] == {("Mira", "Grik"): 11}
    assert log["damage_from"] == {("Mira", "Ogre"): 15, ("Tov", "Ogre"): 9}


def _dialog(overrides, shift=0.0):
    from app.roll_finder import find_rolls
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    segs = [{"_edit_id": f"l{i}", "start": 10.0 + shift + i * 4, "end": 13.0 + shift + i * 4, "speaker_id": s, "text": t}
            for i, (s, t) in enumerate(FIGHT)]
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={"s0"}), "segments": segs, "taken": []},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "s0" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "s0" else ("Mira", {}, ""), sheet_for=lambda c: ({}, ""),
        people=lambda: ["Mira"], targets=lambda: ["Grik the Goblin", "Ogre"], speakers=lambda: [],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:00:{int(s):02d}")


def _rows(d):
    return {x["key"]: x for x in d.all_rows if x["type"] == "roll"}


def test_target_on_the_first_row_applies_under_it_and_stays_after_a_move(app):
    ov = {}
    d = _dialog(ov)
    rows = _rows(d)
    attack, damage = rows["line:l3|0"], rows["line:l6|0"]
    assert d._parent[damage["key"]] == attack["scene"] == d._parent[attack["key"]]   # v2.61: both in the attack's folder
    d._set_combat(attack["key"], "target", "Grik the Goblin", "")
    d._set_combat(damage["key"], "effect", "killed", "")
    rows = _rows(d)
    assert rows["line:l6|0"]["vs"] == "Grik the Goblin" and rows["line:l6|0"]["effect"] == "killed"
    log = d.log_rows()
    assert sum(1 for r in log if r.get("effect") == "killed") == 1
    d.close()
    d = _dialog(ov, shift=3.0)                                           # found a little later: still there
    rows = _rows(d)
    assert rows["line:l6|0"]["vs"] == "Grik the Goblin" and rows["line:l6|0"]["effect"] == "killed"
    d.close()


def test_suggestions_are_not_counted_until_chosen(app):
    ov = {}
    d = _dialog(ov)
    rows = _rows(d)
    assert rows["line:l6|0"]["effect_suggest"] == "killed" and rows["line:l3|0"]["effect_suggest"] == ""   # one per roll
    assert rows["line:l10|0"]["effect_suggest"] == "down" and rows["line:l9|0"]["vs_suggest"] == "Ogre"
    assert not any(r.get("effect") for r in d.log_rows())
    d._use_fight_suggestions(rows["line:l9|0"])
    rows = _rows(d)
    assert rows["line:l6|0"]["effect"] == "killed" and rows["line:l10|0"]["effect"] == "down"
    assert rows["line:l9|0"]["vs"] == "Ogre" and rows["line:l10|0"]["vs"] == "Ogre"
    d.close()


def test_summary_shows_kills_and_the_combat_list(app):
    from app.roll_finder_dialog import SUMMARY_COLS, SessionSummaryDialog
    rows = [{"kind": "damage", "start": 34, "character": "Mira", "damage": 11, "vs": "Grik", "effect": "killed"},
            {"kind": "dm_damage", "start": 50, "character": "Mira", "damage": 15, "vs": "Ogre", "effect": "down"}]
    d = SessionSummaryDialog(session_stats(rows), rows=rows, title="Session summary")
    keys = [k for k, _l in SUMMARY_COLS]
    assert {"kills", "downs", "deaths"} <= set(keys)
    t = d.combat_list   # v2.59: a table (What, When, Who, Target / by, Details)
    cells = [[t.item(i, c).text() for c in range(t.columnCount())] for i in range(t.rowCount())]
    assert any(c[0] == "Kill" and c[2] == "Mira" and c[3] == "Grik" for c in cells), cells
    assert any(c[0] == "Went down" and c[2] == "Mira" and c[3] == "Ogre" for c in cells), cells
    d.close()


def test_rows_under_a_linked_damage_roll_are_not_lost(app):
    from app.roll_finder_dialog import RollFinderDialog

    class Fake:
        links = {20.0: {"start": 10.0}}       # the damage roll at 20 s belongs to the attack at 10 s

    def row(key, start, ev_start, kind):
        return {"type": "roll", "key": key, "start": start, "dm_attack": False,
                "event": {"start": ev_start, "check": (kind, None)}}
    rows = [row("A0", 10.0, 10.0, "attack"), row("D0", 20.0, 20.0, "damage"), row("D1", 25.0, 20.0, "damage")]
    ordered, parent, children = RollFinderDialog._grouped(Fake(), rows)
    assert [x["key"] for x in ordered] == ["A0", "D0", "D1"]           # nothing dropped
    assert parent == {"D0": "A0", "D1": "A0"} and [x["key"] for x in children["A0"]] == ["D0", "D1"]
