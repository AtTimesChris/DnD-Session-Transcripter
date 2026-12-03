"""v2.57: one folder per check (what for, asked, roll, against, result), the other side's rolls, one-word asks,
"19 … 19 plus 2", the roller who says the bonus, Go to line from the lines panel."""
from app.roll_finder import (chose_to_fail, contest_outcome, find_rolls, intent_line, pick_against, read_results,
                             repeat_rows, result_lines)

DM = "SPEAKER_DM"


def seg(t, text, sid="SPEAKER_P1", i=None):
    return {"start": float(t), "end": float(t) + 1.5, "text": text, "speaker_id": sid, "_edit_id": i if i is not None else f"e{t}"}


def test_roll_of_and_time_spans():
    assert read_results("Max roll of a 12.")[0]["total"] == 12
    assert read_results("We've been walking for four days.") == []


def test_the_lower_number_with_disadvantage():
    text = "Second one, she rolled a 20, smaller number not the higher one, max roll of 14."
    keep, dropped = pick_against(read_results(text), text)
    assert keep["total"] == 14 and dropped == 20
    text = "He rolled a 9, then he rolled a 16."
    assert pick_against(read_results(text), text, adv="adv")[0]["total"] == 16
    assert pick_against(read_results(text), text, adv="dis")[0]["total"] == 9


def test_guards_rolling_against_a_stealth_check():
    segs = [seg(10, "Stealth check", "SPEAKER_P2"), seg(12, "Stealth check to sneak in? Okay.", DM),
            seg(20, "I'll give the guards disadvantage.", DM), seg(24, "So, the first guard rolling aginst you.", DM),
            seg(26, "Max roll of a 12.", DM), seg(29, "Second one rolled a 20, smaller number, max roll of 14.", DM),
            seg(37, "17 plus 7?"), seg(38, "Yeah, you're in.", DM)]
    e = [x for x in find_rolls(segs, dm={DM}) if x["check"] == ("skill", "Stealth")][0]
    assert e["opposed"] == "Perception"
    assert [(a["total"], a["dropped"]) for a in e["against"]] == [(12, None), (14, 20)]
    assert e["against"][1]["label"] == "second one"
    assert [r["total"] for r in e["results"]] == [24]
    assert contest_outcome(e) == ("pass", "24 against Perception 12, 14")


def test_one_word_ask_from_the_dm():
    segs = [seg(10, "Perception.", DM), seg(14, "Fifteen.")]
    e = find_rolls(segs, dm={DM})[0]
    assert e["check"] == ("skill", "Perception") and [r["total"] for r in e["results"]] == [15]
    assert find_rolls([seg(10, "Perception.", "SPEAKER_P1")], dm={DM}) == []   # a player saying it is not an ask


def _row(key, t, total, die=None, bonus=None, check=("skill", "Deception"), who="Mira"):
    return {"type": "roll", "key": key, "start": float(t), "kind": "roll", "check": check, "character": who, "player": "",
            "dm_attack": False, "result": {"kind": "d20", "total": total, "die": die, "bonus": bonus, "nat": None}}


def test_a_bare_number_then_that_number_plus_a_bonus_is_one_roll():
    fold, uncounted = repeat_rows([_row("a", 10, 19), _row("b", 16, 21, die=19, bonus=2)])
    assert fold == {"a": "b"} and uncounted == {"a"}
    fold, _u = repeat_rows([_row("a", 10, 15), _row("b", 16, 21, die=19, bonus=2)])
    assert fold == {}


def test_an_ask_is_not_answered_by_another_skill():
    ask = dict(_row("p", 10, None, check=("skill", "Perception"), who=""), result=None)
    fold, _u = repeat_rows([ask, _row("d", 20, 21, die=19, bonus=2)])
    assert "p" not in fold


def test_what_for_and_what_came_of_it():
    segs = [seg(0, "Nice weather today, isn't it?"), seg(5, "So I'm going to swap his sword for the keys."),
            seg(12, "Do you want to beat his perception with a...", DM), seg(40, "18 plus 7"),
            seg(45, "He rolled a 3.", DM), seg(48, "Okay.", DM), seg(49, "He has no idea you swapped them,", DM),
            seg(51, "and lets you leave.", DM), seg(60, "Right, the next morning…", DM)]
    assert intent_line(segs, {"SPEAKER_P1"}, 12)["text"].startswith("So I'm going to swap")
    assert intent_line(segs, {"SPEAKER_P2"}, 12) is None
    outcome, lines = result_lines(segs, {DM}, 46.5)
    assert outcome is None and [s["text"] for s in lines] == ["He has no idea you swapped them,", "and lets you leave."]
    outcome, lines = result_lines([seg(10, "Do you believe him?", DM), seg(12, "For once, everyone believes you.", DM)], {DM}, 5)
    assert outcome == "pass" and lines[0]["text"] == "For once, everyone believes you."
    assert result_lines(segs, set(), 46.5) == (None, [])


def test_choosing_not_to_resist():
    segs = [seg(10, "Honestly, I'm naturally going to believe.", "SPEAKER_P2"), seg(14, "It's in his character.", "SPEAKER_P2")]
    assert chose_to_fail(segs, 5, 20)["text"].startswith("Honestly")
    assert chose_to_fail([seg(10, "I don't believe a word of it.")], 0, 20) is None


# ---------- the window ----------
def test_folder_rows_in_the_roll_finder():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from test_v254_review import _dialog
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    heads = [x for x in d.all_rows if x.get("role") == "check"]
    assert heads, "the Stealth check is a folder"
    h = heads[0]
    kids = d._children.get(h["key"]) or []
    assert any(k["type"] == "roll" for k in kids) and h["main_key"] in {k["key"] for k in kids}
    assert all(r["kind"] != "line" for r in d.log_rows())   # a folder's own lines are never in the roll log
    # P on the folder sets its roll and ticks the folder and everything in it
    d.table.setCurrentCell(d.shown.index(h), 0)
    d._key_outcome("pass")
    assert overrides[(h["main_key"], "outcome")] == "pass" and overrides[(h["key"], "checked")] == "1"
    d.close()


def test_go_to_line_uses_the_line_clicked_in_the_lines_panel():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from test_v254_review import _dialog
    overrides, saved = {}, []
    d = _dialog(overrides, saved)
    went = []
    d.ctx.go_to = lambda eid: went.append(eid)
    d._show_context(0)
    d._go(0)
    assert went[-1] == d.shown[0]["edit_id"]
    d.ctx_table.setCurrentCell(len(d.ctx_lines) - 1, 2)
    d._go_from = "ctx"   # as a click in the lines panel sets it
    d._go(0)
    assert went[-1] == d.ctx_lines[-1].get("_edit_id")
    d._show_context(0)   # choosing a roll again: Go to goes to the roll
    d._go(0)
    assert went[-1] == d.shown[0]["edit_id"]
    d.close()
