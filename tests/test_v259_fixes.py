"""v2.59: fixes from the v2.52-v2.58 screen tests: Play from here from the line clicked, Enter in Target / by saves it,
no new search after a choice, row lists made only when shown, Bladesong only on a Bladesinger, "what kind of damage"
is not an ask, "roll to lockpick" is a DEX check, "give them disadvantage" is the other side's, Re-rolled choice,
both sides of a contest, every kind in the filter, the summary's Combat table."""
import pytest
from app.roll_finder import check_label, detect_advantage, detect_check, find_rolls, session_stats


@pytest.fixture
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def seg(t, text, sid="P1"):
    return {"start": float(t), "end": float(t) + 1.5, "text": text, "speaker_id": sid, "_edit_id": f"e{t}"}


def test_damage_type_question_is_not_an_ask():
    assert detect_check("What sort of damage do you want to do?") is None
    assert detect_check("Which type of damage is it?") is None
    assert detect_check("Roll damage.") == ("damage", None)


def test_lockpicking_ask_is_a_dex_check():
    assert detect_check("Right, roll to lockpick.") == ("check", "DEX")
    assert detect_check("Roll your thieves tools.") == ("check", "DEX")
    assert detect_check("Fine, I'm lockpicking it then.") is None   # said, not asked


def test_a_newer_lockpick_ask_takes_the_number_from_an_older_deception_ask():
    segs = [seg(10, "You should do a deception check.", "P2"), seg(70, "Right, roll to lockpick.", "DM"),
            seg(88, "18 plus 3, and it's open.")]
    events = find_rolls(segs, dm={"DM"})
    owner = [e for e in events if any(r.get("total") == 21 for r in e["results"])]
    assert len(owner) == 1 and owner[0]["check"] == ("check", "DEX")


def test_disadvantage_given_to_the_other_side_is_not_this_roll():
    assert detect_advantage({"adv_text": "I'll give the guards disadvantage. 17 plus 7?"}) == ("", "")
    assert detect_advantage({"adv_text": "They have advantage on it. 12"}) == ("", "")
    assert detect_advantage({"adv_text": "I'll give you advantage. 17"})[0] == "adv"


def test_healing_has_a_proper_label():
    assert check_label(("healing", None)) == "Healing"


def test_contest_side_text():
    from app.roll_finder_dialog import _side
    assert _side({"die": 17, "bonus": 7, "total": 24}) == "17 + 7 = 24"
    assert _side({"total": 12}) == "12" and _side({"nat": 1, "total": None}) == "natural 1" and _side(None) == ""


def _dialog(overrides, plays=None):
    from test_v254_review import _dialog as base
    d = base(overrides, [])
    if plays is not None:
        d.play = lambda a, b: plays.append((a, b))
    return d


def test_play_from_here_uses_the_line_clicked_in_the_lines_below(app):
    plays = []
    d = _dialog({}, plays)
    d._show_context(0)
    d._play_on()
    first = plays[-1][0]
    assert first == (d.shown[0]["event"]["start"] if d.shown[0]["type"] == "roll" else d.shown[0]["start"])
    d.ctx_table.setCurrentCell(len(d.ctx_lines) - 1, 2)
    d._go_from = "ctx"   # as a click in the lines panel sets it
    d._play_on()
    assert plays[-1][0] == float(d.ctx_lines[-1]["start"]) != first
    d.close()


def test_a_choice_does_not_search_the_transcript_again(app):
    overrides = {}
    d = _dialog(overrides)
    calls = []
    real = d.ctx.data
    d.ctx.data = lambda: calls.append(1) or real()
    x = next(y for y in d.all_rows if y.get("side"))
    d._set_combat(x["key"], "target", "Goblin", "")
    assert overrides[(x["key"], "target")] == "Goblin" and not calls
    assert next(y for y in d.all_rows if y["key"] == x["key"])["vs"] == "Goblin"
    d._set_combat(x["key"], "target", "Goblin", "")   # sent again (Enter, then the box losing focus): nothing more
    assert not calls
    d.close()


def test_enter_in_the_target_box_saves_it_instead_of_ticking(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from app.roll_finder_dialog import C_TARGET
    overrides = {}
    d = _dialog(overrides)
    d.show()
    d._expand_all(True)   # v2.61: attacks are folders
    i = next(i for i, x in enumerate(d.shown) if x.get("side") and not d.table.isRowHidden(i))
    key = d.shown[i]["key"]
    d.table.setCurrentCell(i, 0)
    box = d.table.cellWidget(i, C_TARGET)
    box.lineEdit().setFocus()
    QTest.keyClicks(box.lineEdit(), "Harengon Sniper")
    QTest.keyClick(box.lineEdit(), Qt.Key_Return)
    app.processEvents()
    assert overrides.get((key, "target")) == "Harengon Sniper"
    assert not overrides.get((key, "checked"))   # Enter did not tick the row
    d.close()


def test_folded_rows_get_their_lists_when_opened(app):
    from app.roll_finder_dialog import C_WHO
    d = _dialog({})
    parent = next(k for k in d._children)
    i = next(i for i, x in enumerate(d.shown) if d._parent.get(x["key"]) == parent and x["type"] == "roll")
    assert d.table.isRowHidden(i) and d.table.cellWidget(i, C_WHO) is None
    d._expanded.add(parent)
    d._apply_groups()
    assert not d.table.isRowHidden(i) and d.table.cellWidget(i, C_WHO) is not None
    d.close()


def test_every_common_kind_is_in_the_filter(app):
    d = _dialog({})
    kinds = {d.kind.itemData(i) for i in range(d.kind.count())}
    assert {"Death save", "Healing", "Initiative", "Damage taken"} <= kinds
    d.close()


def test_bladesong_only_for_a_character_with_it_on_the_sheet():
    from app.roll_finder_dialog import RollFinderDialog

    class Fake:
        segments = [{"start": 100.0, "text": "I'm going to Bladesong."}]
    e = {"start": 300.0, "end": 305.0}
    assert RollFinderDialog._bladesong(Fake(), e, {"modifiers": {"INT": 3}, "features": ["Bladesong"]})
    assert RollFinderDialog._bladesong(Fake(), e, {"modifiers": {"INT": 1}, "features": ["Sneak Attack"]}) is None


def test_re_rolled_choice_counts_only_the_natural_one():
    from app.roll_finder import contributions
    row = {"kind": "reroll", "character": "Mira", "nat": 1, "nat_dice": 1}
    assert contributions(row) == [("Mira", "nat1", 1)]


def test_re_rolled_is_offered_and_logged(app):
    from app.roll_finder_dialog import OUTCOMES
    assert ("Re-rolled", "reroll") in OUTCOMES
    overrides = {}
    d = _dialog(overrides)
    x = next(y for y in d.all_rows if y["type"] == "roll" and y["kind"] == "roll" and y["result"]
             and y["check"][0] == "skill")
    d._set_outcome(x["key"], "reroll")
    row = next(r for r in d.log_rows() if r["start"] == x["start"] and r.get("check") == check_label(x["check"]))
    assert row["kind"] == "reroll"
    d.close()


def test_summary_combat_counts_suggestions_not_chosen(app):
    from app.roll_finder_dialog import SessionSummaryDialog
    rows = [{"kind": "damage", "start": 34, "character": "Mira", "damage": 11, "vs": "", "effect": "", "effect_suggest": "killed"}]
    d = SessionSummaryDialog(session_stats(rows), rows=rows, title="Session summary", fmt_time=lambda s: "00:00:34")
    box_title = d.combat_list.parent().title()
    assert "1 suggested" in box_title
    cells = [[d.combat_list.item(i, c).text() for c in range(5)] for i in range(d.combat_list.rowCount())]
    assert ["Damage dealt", "", "Mira", "no target set", "11"] in cells
    d.close()
