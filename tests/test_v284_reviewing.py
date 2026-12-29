"""v2.84: reviewing in the roll finder (several rows at once and one undo, counts that filter, follow the editor, what is new,
read-back) and the campaign's figures (session by session, awards, books' stat blocks, conditions). Made-up names only."""
import pytest

from app.choice_steps import ChoiceSteps, certain_new_place, leave_answered, news
from app.conditions_said import condition_lines, conditions_said
from app.manual_roll import read_back
from app.stat_blocks import against_book, book_text, find_blocks, plain_name
from app.trends import awards_over, one_version, rests_on, session_trends
from test_v263_manual import DM, _dialog, seg


@pytest.fixture
def app(tmp_path):
    from PySide6.QtWidgets import QApplication
    from app import window_state
    window_state.configure(str(tmp_path / "ws.ini"))
    return QApplication.instance() or QApplication([])


SEGS = [seg(10, DM, "Mira, roll a perception check."), seg(14, "s1", "That is a 17."), seg(60, DM, "Tov, make a stealth check."),
        seg(64, "s2", "I got a 12."), seg(120, DM, "Mira, give me a history check."), seg(124, "s1", "That is a 9.")]


def timed(d, choices):
    """The stand-in context with times, as the database keeps them (a counter instead of a clock)."""
    times, n = {}, [0]

    def put(k, f, v, when=None):
        n[0] += 1
        if v:
            choices[(k, f)] = v; times[(k, f)] = f"{n[0]:04d}" if when is None else when
        else:
            choices.pop((k, f), None); times.pop((k, f), None)
    d.ctx.set_override, d.ctx.put_back = put, put
    d.ctx.override_times = lambda: dict(times)
    return times, n


def rolls(d):
    return [x for x in d.all_rows if x["type"] == "roll" and x.get("result")]


# ---- one step for undo ----

def test_a_step_goes_back_to_what_was_there_before():
    s = ChoiceSteps()
    before, after = {("a", "who"): "Mira"}, {("a", "who"): "Tov", ("b", "who"): "Tov"}
    assert s.add("Who", before, after, "5", {("a", "who"): "1"}, {("a", "who"): "5", ("b", "who"): "5"}) == 2
    label, back, n = s.newest(after, {("a", "who"): "5", ("b", "who"): "5"})
    assert label == "Who" and n == 2 and sorted(back) == [("a", "who", "Mira", "1"), ("b", "who", "", "")]
    # a single choice made later is undone first; a row changed again since is left out
    assert s.newest(dict(after, c=1) | {("c", "adv"): "adv"}, {("c", "adv"): "9"}) is None
    label, back, n = s.newest({("a", "who"): "Kit", ("b", "who"): "Tov"}, {})
    assert [k for k, *_r in back] == ["b"]
    assert ChoiceSteps().newest({}, {}) is None
    assert s.add("nothing", before, before, "6") == 0


def test_answered_rows_are_left_alone_unless_only_they_are_selected():
    assert leave_answered([("a", True), ("b", False), ("c", False)]) == (["b", "c"], 1)
    assert leave_answered([("a", True), ("b", True)]) == (["a", "b"], 0)
    assert leave_answered([]) == ([], 0)


def test_several_rows_and_undo_in_the_window(app, monkeypatch):
    from app import database
    choices = {}
    d = _dialog(SEGS, choices)
    times, n = timed(d, choices)
    monkeypatch.setattr(database, "now_iso", lambda: f"{n[0]:04d}")
    a, b, c = rolls(d)
    d._set_choice(a["key"], "outcome", "fail"); d._rebuild()
    start, when = dict(choices), dict(times)
    d._bulk(rolls(d), ("outcome", "pass", "Pass"))
    assert choices[(a["key"], "outcome")] == "fail"                      # answered: left as it was
    assert choices[(b["key"], "outcome")] == choices[(c["key"], "outcome")] == "pass"
    d._bulk(rolls(d)[:2], "checked")
    assert choices[(b["key"], "checked")] == "1"
    d._undo_last_choice()
    assert (b["key"], "checked") not in choices and choices[(b["key"], "outcome")] == "pass"
    d._undo_last_choice()
    assert choices == start and times == when                           # with its own time again
    d._bulk(rolls(d)[:1], ("outcome", "pass", "Pass"))                    # only that row selected: on purpose
    assert choices[(a["key"], "outcome")] == "pass"
    d._undo_last_choice()
    assert choices == start
    d.close()


def test_several_rows_set_asked_for_only_where_it_fits(app, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    choices = {}
    d = _dialog(SEGS + [seg(200, "s1", "You take 6 damage.")], choices)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: ("Insight check", True))
    d._bulk(list(d.all_rows), "check")
    assert {k for (k, f) in choices if f == "check"} and all(f == "check" for (_k, f) in choices)
    keys = {x["key"] for x in d.all_rows if x["type"] == "roll" and not x["dm_attack"]}
    assert {k for (k, _f) in choices} <= keys
    d.close()


# ---- the window ----

def test_the_counts_filter_the_rows(app):
    d = _dialog(SEGS, {})
    x = rolls(d)[0]
    d._set_choice(x["key"], "outcome", "pass"); d._rebuild()
    assert 'href="pass"' in d.status.text() and "1 passed" in d.status.text()
    d.status.linkActivated.emit("pass")
    assert [y["key"] for y in d.shown] == [x["key"]]
    d.status.linkActivated.emit("all")
    assert len(d.shown) > 1
    d.close()


def test_following_both_ways_without_a_loop(app):
    from PySide6.QtTest import QTest
    d = _dialog(SEGS, {})
    asked = []
    d.ctx.follow = asked.append
    d.group.setChecked(False)
    d.table.setCurrentCell(0, 0); QTest.qWait(200)
    assert asked == []                                                     # off until switched on
    d._set_following(True); QTest.qWait(200); asked.clear()
    d.editor_line_changed("e64"); QTest.qWait(250)
    assert d.shown[d.table.currentRow()]["edit_id"] == "e64" and asked == []   # the editor is not told what it said itself
    i = next(i for i, x in enumerate(d.shown) if x["edit_id"] == "e124")
    d.table.setCurrentCell(i, 0); QTest.qWait(250)
    assert asked == ["e124"]
    d._edits = {"e124": "changed"}
    d.editor_line_changed("e14"); QTest.qWait(250)
    assert d.table.currentRow() == i                                      # corrections waiting for Apply: it stays
    d._edits = {}
    d._set_following(False); d.close()


def test_playing_over_and_over_starts_a_little_before(app):
    d = _dialog(SEGS, {})
    played = []
    d.ctx.play_again = lambda a, b: played.append((a, b))
    i = next(i for i, x in enumerate(d.shown) if x["edit_id"] == "e64")
    d._play_over(i)
    assert played == [(d.shown[i]["start"] - 2.0, 66.0)]
    d.close()


def test_what_is_new_since_the_last_search(app):
    row = lambda k, **kw: dict({"key": k, "kind": "roll", "total": 5, "character": "Mira", "check": "Insight check", "outcome": ""}, **kw)
    got = news([row("a"), row("b"), row("c")], [row("a"), row("b", total=7, outcome="pass"), row("d")])
    assert got == {"new": ["d"], "changed": {"b": "number 5, Pass / fail not known"}, "gone": 1}
    assert news([], [row("a")]) is None and news([row("x"), row("y"), row("z")], [row("a")]) is None
    segs = [dict(s) for s in SEGS]
    d = _dialog(segs, {})
    segs[3]["text"] = "I got a 15."
    d._look_again()
    d.show_filter.setCurrentIndex(d.show_filter.findData("changed"))
    assert [x["edit_id"] for x in d.shown] == ["e64"] and "number 12" in d._was[d.shown[0]["key"]]
    d._look_again()
    assert not d._new_keys
    d.close()


def test_choices_on_an_ask_go_to_the_number_found_later(app):
    asks = {"e10": 1}
    assert certain_new_place([{"total": 4}], "e10", asks) == "e10"
    assert certain_new_place([{"total": 4}, {"total": 5}], "e10", asks) is None
    assert certain_new_place([None], "e10", asks) is None and certain_new_place([{"total": 4}], "e10", {"e10": 2}) is None
    choices = {("line:e10|ask", "who"): "Tov"}
    d = _dialog(SEGS, choices)
    x = rolls(d)[0]
    assert x["character"] == "Tov" and choices == {("line:e10|ask", "who"): "Tov"}   # shown, nothing written
    d._set_choice(x["key"], "who", ""); d._rebuild()
    assert choices == {} and rolls(d)[0]["character"] == "Mira"
    d.close()
    d = _dialog(SEGS, {("line:e10|ask", "outcome"): "none"})             # "never rolled" is not about this number
    assert rolls(d)[0]["outcome"] != "none"
    d.close()


def test_who_and_asked_for_in_the_details_pane(app):
    from PySide6.QtWidgets import QComboBox
    choices = {}
    d = _dialog(SEGS, choices)
    x = rolls(d)[0]
    d.group.setChecked(False)
    i = next(i for i, y in enumerate(d.shown) if y["key"] == x["key"])
    d.table.setCurrentCell(i, 0); d._show_details(i)
    box = next(b for b in d._detail_edit.findChildren(QComboBox) if b.currentText() == "Perception check")
    box.setCurrentText("Insight check")
    assert choices[(x["key0"], "check")] == "Insight check"
    d.close()


def test_read_back_says_what_the_row_does_not_show(app):
    a = {"check": "Perception check", "total": 17, "who": "Mira", "adv": "", "outcome": "pass", "nat": None}
    assert read_back(a, dict(a))[1] == []
    assert read_back(a, dict(a, total=None, who="Tov"))[1] == ["Number", "Who"]
    assert "17" in read_back(a, dict(a))[0] and read_back(a, None)[1]
    choices = {}
    d = _dialog(SEGS, choices)
    d._save_roll({"check": "Insight check", "total": 11, "who": "Tov", "lines": {"roll": "e120"}, "checked": True}, SEGS[4], None, {}, None, [])
    assert ("added|1", "added") in choices
    d._undo_last_choice()
    assert ("added|1", "added") not in choices
    d.close()


def test_add_roll_opens_only_what_is_used(app):
    from app.roll_finder_dialog import AddRollDialog

    def box(existing):
        return AddRollDialog(["Mira", "Tov"], "x", "00:00:10", lines=SEGS, anchor_id="e14", existing=existing)
    d = box({"check": "Perception check", "who": "Mira", "total": 17})
    assert d._against_rows[0].isHidden() and d._reroll_rows[0].isHidden() and d.dc.isHidden()
    d.more_btn.setChecked(True); assert not d.dc.isHidden() and not d.their_rolls.isHidden(); d.more_btn.setChecked(False)   # v2.129
    d.their_rolls.setChecked(True); d.reroll_box.setChecked(True)
    assert not d._against_rows[0].isHidden() and not d._reroll_rows[0].isHidden()
    d.against[0][0].setText("12"); d.their_rolls.setChecked(False)
    assert not d._against_rows[0].isHidden() and d.values()["against"][0]["total"] == 12   # something in it: stays open
    d = box({"check": "Perception check", "who": "Mira", "total": 17, "rerolls": [{"total": 3}]})
    assert d.reroll_box.isChecked() and d.values()["rerolls"][0]["total"] == 3


def test_a_number_key_chooses_the_kind_of_a_possible_roll(app):
    from app.roll_finder_dialog import PossibleRollsDialog
    d = _dialog(SEGS, {})
    cand = {"start": 14.0, "end": 16.0, "speaker_id": "s1", "number": 17, "text": "That is a 17.", "reviewed": False, "key": "possible|14",
            "edit_id": "e14", "probably": "", "why": "after an ask"}
    d._possible_list = lambda: [cand]
    got = []
    d._accept_possible = got.append
    w = PossibleRollsDialog(d)
    w.accept_current(w.KINDS[3]); w.accept_current()
    assert got[0]["probably"] == "Initiative" and got[1]["probably"] == "" and cand["probably"] == ""
    w.close(); d.close()


# ---- the figures ----

def log(session, who, start, **kw):
    return dict({"kind": "roll", "key": f"{session}{start}", "session": session, "character": who, "player": "", "role": "", "start": float(start),
                 "check": "Attack roll", "check_kind": "attack", "outcome": "", "checked": True}, **kw)


def test_a_session_transcribed_twice_counts_once():
    logs = [("r1", "One.wav", [log("", "Mira", 1)]), ("r2", "One.wav", [log("", "Mira", 1, checked=False)]), ("r3", "Two.wav", []), ("r4", "Two.wav", [])]
    assert [run for run, _n, _r in one_version(logs)] == ["r1", "r4"]


def test_sessions_side_by_side():
    rows = [log("One", "Mira", 10, outcome="pass", total=18, die=12), log("One", "Mira", 20, outcome="fail", total=6, die=2),
            log("One", "Mira", 30, kind="damage", damage=9, check_kind="damage"), log("Two", "Tov", 5, outcome="pass", total=20, die=15)]
    one, two = session_trends(rows)
    assert (one["session"], one["hits"], one["dealt"], one["average"]) == ("One", "1 of 2 (50%)", 9, "7.0 (2)")
    assert two["hits"] == "1 of 1 (100%)" and one["ticked"] == "3 of 3 (100%)"
    assert session_trends(rows, "Tov")[0]["rolls"] == 0


def test_awards_over_a_campaign_do_not_mix_the_sessions():
    from app.achievements import achievements
    from app.luck import luck_table
    rows = [log("One", "Mira", t, outcome="pass", die=3) for t in (10, 30)] + [log("Two", "Mira", t, outcome="fail", die=18) for t in (20, 40)]
    assert not any(a["award"] == "streak" for a in achievements(rows))
    assert luck_table(rows + [log("Two", "Mira", 50, die=2)])[0]["low_run"] is None
    hits = [log("One", "Mira", 10, kind="damage", damage=8), log("Two", "Tov", 5, kind="damage", damage=12)]
    got = {a["award"]: a for a in achievements(hits)}
    assert "first_blood" not in got and got["big_hit"]["session"] == "Two"
    assert dict(awards_over(hits))["Mira"] >= 1


def test_an_award_gets_your_title(app):
    choices = {}
    d = _dialog(SEGS, choices)
    x = rolls(d)[0]
    d._set_choice(x["key"], "checked", "1"); d._rebuild()
    d.show_filter.setCurrentIndex(0)
    d.log_rows_were = d.log_rows
    d.log_rows = lambda: [dict(r, nat=20) for r in d.log_rows_were()]
    d._summary(); w = d._summary_win
    w.rename_award("nat20", "Golden Dice")
    assert choices[("award|nat20", "title")] == "Golden Dice"
    assert any("Golden Dice" in w.awards_list.item(i).text() for i in range(w.awards_list.count()))
    w.rename_award("nat20", "")
    assert ("award|nat20", "title") not in choices
    assert w.rests.text().startswith("Rests on ")
    w.close(); d.close()


def test_what_a_figure_rests_on():
    rows = [log("One", "Mira", 10), log("One", "Mira", 20, checked=False), log("One", "Mira", 30, check_kind="skill", checked=False)]
    assert rests_on(rows, "Stats", 40) == "Rests on 3 rows, 1 of them ticked ✓ (33%) · 40% of the session checked"
    assert "2 attack and damage rows" in rests_on(rows, "Combat (2)")
    assert rests_on([{"kind": "roll"}], "Stats") == ""


BOOK = ("# Bog Rat Tales\nThe Bog Rat is feared.\n\n>## Bog Rat\n>*Small Beast*\n>___\n>- **Armor Class** 13\n>- **Hit Points** 11 (2d8)\n\n"
        "## Bog Rat King\n\n## Next\n**Armor Class** 18\n**Hit Points** 90\n")


def test_a_creature_in_your_books():
    assert plain_name("Bog rat 2 (the big one)") == "Bog rat"
    got = find_blocks([("Bog Book", BOOK), ("Copy", BOOK)], ["bog rat 2", "Bog Rat King", "Heron"])
    assert got == {"bog rat 2": [(13, 11, "Bog Book")]}                    # the king's heading has no block of its own
    rows = [log("", "Mira", 1, vs="Bog Rat", total=12, outcome="pass"), log("", "Mira", 2, vs="Bog Rat", total=15, outcome="pass"),
            log("", "Mira", 3, vs="Bog Rat", total=9, outcome="pass", nat=20)]
    assert against_book(rows, "bog rat", 13) == [(1.0, 12, "pass")]
    text = book_text([(13, 11, "Bog Book")], {"target": "Bog Rat", "damage": 14, "killed_by": ""}, rows)
    assert "book: AC 13, 11 HP (Bog Book)" in text and "hit with 12" in text and "14 damage on 11 HP" in text
    assert book_text([], {"target": "x"}, rows) == ""


def test_conditions_the_dm_says():
    segs = [seg(10, DM, "Okay, you are frightened."), seg(20, DM, "You're frightened, so roll with disadvantage."), seg(30, "s1", "I am poisoned."),
            seg(40, DM, "If you are poisoned, tell me."), seg(50, DM, "Is he stunned?"), seg(55, DM, "It is 11 exactly, otherwise you are prone."), seg(300, DM, "Mira's blinded by the light."),
            seg(400, DM, "You're not frightened anymore."), seg(500, DM, "The door is charmed.")]
    got = conditions_said(segs, {DM}, ["Mira Vale"])
    assert [(x["start"], x["who"], x["condition"], x["on"]) for x in got] == [
        (10.0, "", "frightened", True), (300.0, "Mira Vale", "blinded", True), (400.0, "", "frightened", False)]
    assert "frightened: over" in condition_lines(got, lambda t: f"{t:.0f}")[-1]


def test_damage_per_fight_as_bars():
    from app.session_note import fight_bars
    rows = [log("", "Mira", 10, total=15, outcome="pass"), log("", "Mira", 12, kind="damage", damage=20), log("", "Tov", 30, total=9),
            log("", "Tov", 32, kind="damage", damage=5), {"kind": "taken", "key": "t", "start": 40.0, "amount": 10, "target": "Tov"}]
    out = "\n".join(fight_bars(rows))
    assert "| Mira | ██████████ 20 |  |" in out and "| Tov | ██ 5 | █████ 10 |" in out
    assert fight_bars([]) == []
