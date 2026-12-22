"""v2.84, roll finder part A: reading numbers and asks. Made-up lines and names."""
import pytest

from app import roll_hints as rh
from app import roll_finder_dialog as rfd
from app.possible_rolls import asked_back, possible_rolls
from app.roll_finder import find_rolls, read_results
from test_v263_manual import _dialog, seg as _seg
from test_v264_usability import app   # noqa: F401  (a fixture)


SID = {"DM": "s0", "S1": "s1", "S2": "s2"}   # S1 plays Mira, S2 plays Tov


def seg(_i, t, text, who):
    return _seg(t, SID[who], text)


def one(text):
    rows = [r for r in read_results(text) if r["kind"] != "dc"]
    return [(r["kind"], r.get("die"), r.get("bonus"), r.get("total")) for r in rows]


# ---- reading numbers ----
@pytest.mark.parametrize("text, rows", [
    ("Twenty-two.", [("d20", None, None, 22)]), ("Thirty-one?", [("d20", None, None, 31)]),   # a hyphen is not a minus
    ("14-1", [("d20", 14, -1, 13)]), ("14 minus one", [("d20", 14, -1, 13)]),
    ("6-6", []), ("6-1-2-2", [("damage", None, None, 11)]), ("3-2-1", []), ("1-2-3-4", []), ("1-11", []), ("nine-five", []), ("40-10", []),
    ("16 plus 4, 20.", [("d20", 16, 4, 20)]), ("7 plus 3 is 10?", [("d20", 7, 3, 10)]), ("12, so that's 17", [("d20", 12, 5, 17)]),
    ("I got 7 plus 4, plus 1.", [("d20", 7, 5, 12)]),
    ("Six plus three. Six plus three, that hits.", [("d20", 6, 3, 9)]), ("It's 15. It's 15 plus one.", [("d20", 15, 1, 16)]),
    ("19 to hit, 12 plus 4, 16", [("d20", None, None, 19), ("d20", 12, 4, 16)]),              # two attacks stay two
    ("17 plus 5. 12 plus 5.", [("d20", 17, 5, 22), ("d20", 12, 5, 17)]),
])
def test_numbers_in_a_line(text, rows):
    assert one(text) == rows


def test_a_sum_that_does_not_add_up_is_kept_and_noted():
    r = read_results("One plus six, that's 21.")[0]
    assert r["total"] == 21 and r["sum_odd"] == "1 + 6 is 7, but 21 was said"
    r = read_results("18 plus three so that's five")[0]
    assert r["total"] == 21 and "5 was said" in r["sum_odd"]   # 5 cannot be the total of an 18


def test_said_then_corrected():
    for text, total, first in (("17, no, 19.", 19, 17), ("19, sorry, 16?", 16, 19), ("19? No, minus one, 18.", 18, 19), ("It's a 14. No, 12.", 12, 14)):
        (r,) = read_results(text)
        assert (r["total"], r["corrected_from"]) == (total, first), text
    (r,) = read_results("Hits you for 5 points. No, 3 points of damage.")
    assert (r["kind"], r["total"], r["corrected_from"]) == ("damage", 3, 5)
    for text in ("Four. No, four, sorry.", "No, it's that one.", "Mine is plus 4. No, plus 5."):
        assert not any(r.get("corrected_from") for r in read_results(text)), text


def test_an_ask_cut_in_two_lines():
    ev = find_rolls([seg(1, 0, "So you need a strength", "DM"), seg(2, 4, "check.", "DM"), seg(3, 7, "Seventeen.", "S1")], dm={"s0"})
    assert ev[0]["check"] == ("check", "STR") and ev[0]["results"][0]["total"] == 17


# ---- hints ----
def row(total, t=10.0, check=("skill", "Stealth"), bonus=None, options=None, **more):
    r = {"kind": "d20", "die": total - bonus if bonus is not None else None, "bonus": bonus, "total": total, "nat": None}
    return dict({"type": "roll", "kind": "roll", "key": f"k{t}", "start": t, "check": check, "result": r, "summary": None, "character": "Mira Vale",
                 "player": "Sam", "sid": "S1", "info": {"options": options or {}}, "outcome": "", "adv": "", "event": {"start": 0}}, **more)


def lines(*rows):
    return rh.Lines([{"start": t, "speaker_id": s, "text": x} for t, s, x in rows], {"DM"})


def test_a_die_named_before_the_number():
    assert "a d8 was asked for 5 s before" in rh.die_flag(row(5), lines((5, "DM", "Roll me a d8.")))
    assert "2d4 was asked for" in rh.die_flag(row(6), lines((5, "DM", "Roll 2d4.")))
    assert "more than the 1d6" in rh.die_flag(row(9), lines((5, "DM", "Roll a d6.")))
    for said in ((5, "DM", "Roll a d20."), (5, "DM", "Roll a d8 plus 3 damage."), (-20, "DM", "Roll me a d8.")):
        assert rh.die_flag(row(5), lines(said)) == ""
    assert rh.die_flag(row(5), lines((3, "DM", "Roll me a d8."), (7, "DM", "Now give me a stealth check."))) == ""


def test_a_total_out_of_reach():
    assert "24 is out of reach for Mira on Stealth check (20 + 2 = 22)" in rh.reach_flag(row(24, options={2: "x"}))
    assert rh.reach_flag(row(22, options={2: "x"})) == "" and rh.reach_flag(row(24)) == ""   # no sheet: nothing said
    assert rh.reach_flag(row(24, options={2: "x"}), ("Guidance", 4, 0)) == ""
    sheet = {"weapons": [{"attack": 6}], "spellcasting": [{"attack": 7}]}
    assert rh.reach_flag(row(26, check=("attack", None), options={2: "x"}, summary=sheet)) == ""


def test_temporary_bonuses():
    near = rh.temp_near(row(21, bonus=7), lines((2, "S2", "I give you guidance.")))
    assert rh.temp_note(row(21, bonus=7, options={3: "x"}), near).startswith("temporary bonus: said +7, sheet +3; Guidance")
    assert rh.temp_note(row(10, bonus=3, options={3: "x"}), near) == "" and rh.temp_note(row(21, bonus=9, options={3: "x"}), near) == ""
    assert rh.temp_bonuses("Bless you!") == [] and rh.temp_bonuses("I don't have guidance.") == [] and rh.temp_bonuses("I cast bless.") == [("Bless", 4)]


def test_a_dc_said_once():
    said = lines((0, "DM", "Give me a DC 12 acrobatics check."))
    acro = ("skill", "Acrobatics")
    assert rh.dc_for(row(15, 60, acro), said) == (12, 0.0) and rh.dc_for(row(15, 200, acro), said) is None
    assert rh.dc_for(row(15, 60, ("skill", "History")), said) is None                                 # another check
    assert rh.dc_for(row(15, 60, acro, sid="DM"), said) is None                                       # the DM's own number
    assert rh.dc_for(row(15, 60, acro), lines((0, "DM", "DC 12 acrobatics check."), (30, "DM", "First hit, that misses."))) is None
    assert rh.dc_for(row(15, 60, acro), lines((0, "DM", "DC 12 acrobatics check."), (50, "DM", "DC's now 14."))) == (14, 50.0)
    assert rh.dc_for(row(15, 20, ("unknown", None)), lines((0, "DM", "DC-14."))) == (14, 0.0)
    assert rh.dc_in("With a DC of 15 the target creature saves") is None


def test_everyone_and_missing_answers():
    assert all(rh.everyone_asked(t) for t in ("I need you all to make a wisdom save.", "Con save from everyone, please.", "Everyone roll stealth."))
    assert not rh.everyone_asked("Give me a wisdom save.") and not rh.everyone_asked("Does everyone have a wisdom save?")
    assert rh.not_heard(["Mira Vale", "Tobin", "Oric"], ["Mira", "", "Oric"]) == ["Tobin"]


def test_two_dice_for_one_roll():
    a, b = row(8, 10, adv="adv"), row(20, 13, adv="adv")
    assert rh.second_dice([a, b], lines()) == {a["key"]: b["key"]}
    a["adv"] = b["adv"] = "dis"
    assert rh.second_dice([a, b], lines()) == {b["key"]: a["key"]}
    assert rh.second_dice([a, dict(b, checked=True)], lines()) == {} and rh.second_dice([row(8, 10), row(20, 13)], lines()) == {}
    (r,) = read_results("I rolled a two and a three.")
    assert rh.pair_used(r, "adv")[0]["total"] == 3 and rh.pair_used(r, "dis")[0]["total"] == 2 and "set Adv / Dis" in rh.pair_used(r, "")[1]


def test_contest_winner():
    assert rh.contest_winner(14, [12, None])[0] == "pass" and rh.contest_winner(9, [12])[0] == "fail"
    assert "a tie" in rh.contest_winner(12, [12])[1] and rh.contest_winner(None, [12]) == ("", "")


# ---- in the window ----
def test_rows_in_the_roll_finder(app):   # noqa: F811
    segs = [seg(1, 0, "Give me a DC 12 acrobatics check.", "DM"), seg(2, 5, "17, no, 15.", "S1"),
            seg(3, 300, "I need you all to make a wisdom save.", "DM"), seg(4, 305, "14.", "S1"), seg(5, 330, "Lovely cave, this.", "S2")]
    d = _dialog(segs)
    x = next(x for x in d.all_rows if x["type"] == "roll" and x.get("result") and x["start"] == 5)
    assert x["result"]["total"] == 15 and "said 17 first, then corrected" in x["odd"]
    assert x["outcome"] == "pass" and "against DC 12" in x["odd"] and not x["manual"]
    assert [y["text"] for y in d.all_rows if y.get("role") == "missing"] == ["Tov: no number heard"]
    d.close()


def test_open_asks_window(app):   # noqa: F811
    segs = [seg(1, 0, "Give me a stealth check.", "DM"), seg(2, 100, "Give me a history check.", "DM"), seg(3, 104, "15.", "S1")]
    d = _dialog(segs)
    played = []; d.play = lambda a, b: played.append((a, b))
    win = rfd.OpenAsksDialog(d); win.show(); app.processEvents()
    assert [win.table.item(r, 3).text() for r in range(win.table.rowCount())] == ["Stealth check"]
    win.play_current(); assert played == [(0.0, 30.0)]
    key = win.items[0]["key"]; win.never_current()
    assert win.table.rowCount() == 0 and d.ctx.overrides()[(key, "outcome")] == "none" and d.ctx.overrides()[(key, "reason")] == "never rolled"
    win.close(); d.close()


# ---- Possible rolls ----
def test_a_number_asked_back_is_a_possible_roll():
    assert asked_back("Is it a 13?") == 13 and asked_back("Did you not get a 20?") == 20 and asked_back("You got 16?") == 16
    assert asked_back("Is it a 13.") is None and asked_back("Did you get two?") is None and asked_back("Is it 20 feet?") is None
    segs = [seg(1, 0, "Is it a 13?", "S2"), seg(2, 100, "Give me a stealth check.", "DM"), seg(3, 103, "Um, 15.", "S1")]
    out = possible_rolls(segs, dm={"s0"})
    assert [(c["number"], c["asked_back"]) for c in out] == [(15, False), (13, True)]
    assert possible_rolls([seg(1, 0, "13.", "S1"), seg(2, 3, "Is it a 13?", "S2")], [0.0], {"s0"}) == []   # its number is a row


def test_play_from_the_ask(app, monkeypatch):   # noqa: F811
    segs = [seg(1, 0, "Hello.", "S1")]
    d = _dialog(segs)
    cand = {"key": "possible|20.0", "start": 20.0, "end": 21.0, "edit_id": "e1", "speaker_id": "S1", "text": "15.", "number": 15, "why": "", "score": 1,
            "reviewed": False, "probably": "", "trigger_text": "Roll stealth", "trigger_start": 12.0}
    monkeypatch.setattr(d, "_possible_list", lambda: [cand])
    played = []; d.play = lambda a, b: played.append((a, b))
    win = rfd.PossibleRollsDialog(d); win.show(); app.processEvents()
    win.play_from_ask(); win.play_current()
    assert played == [(12.0, 21.0), (20.0, 21.0)]
    buttons = [win.add_btn, win.dismiss_btn, win.ask_btn, win.asks_btn]
    assert len({b.y() for b in buttons}) == 1 and win.minimumSizeHint().width() <= 1250   # one row at the default size
    win.close(); d.close()
