"""v2.108: Possible rolls shows the rows that are probably rolls; counts, modifiers and numbers already in the list are one click away. Made-up lines."""
import pytest

from app import roll_finder_dialog as rfd
from app.possible_rolls import _number_in, less_likely, possible_rolls, said_plainly
from test_v263_manual import _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)


def cand(text, n, start=20.0, who="s1", **more):
    return {"text": text, "number": n, "start": start, "speaker_id": who, "told": False, "back": False, **more}


@pytest.mark.parametrize("text, n, why", [
    ("One of them is still standing.", 1, "a small number in a sentence"), ("I have plus five on that.", 5, "a modifier"), ("There are 12 goblins here.", 12, "a number of something"),
    ("5, 10, 15, 20", 20, "counting feet"), ("Is it 4?", 4, ""), ("I rolled a 3 there.", 3, ""), ("That is 12 to hit.", 12, ""), ("That's 8 fire damage.", 8, ""),
    ("Fifteen.", 15, ""), ("Not 20.", 20, ""), ("It's a six", 6, ""), ("So that would be 17", 17, "")])
def test_why_a_row_is_less_likely(text, n, why):
    assert less_likely(cand(text, n)) == why


def test_a_number_that_is_in_the_list_already():
    rolls = [(15.0, 17, "s2"), (15.0, None, "s2")]
    assert less_likely(cand("17.", 17), rolls) == "that number is in the list already"
    assert less_likely(cand("17.", 17, start=30.0), rolls) == ""                                              # too long after it
    assert less_likely(cand("17.", 17, start=10.0), rolls) == "" and less_likely(cand("17.", 17, start=10.0, who="s2"), rolls)   # before it: two people can roll the same


def test_told_or_said_back_is_never_a_count():
    assert less_likely(cand("There are 12 goblins here.", 12, told=True)) == "" and less_likely(cand("There are 12 goblins here.", 12, back=True)) == ""


def test_the_number_of_a_line_is_not_its_last_small_word():
    assert _number_in("That is 7 for the first one.") == 7 and _number_in("It's 14, no, 12.") == 12 and _number_in("Two or three") == 3 and _number_in("Hello") is None


def test_lines_that_are_the_number_come_first():
    rows = possible_rolls([seg(0, "s0", "Roll me a stealth check."), seg(2, "s1", "I think it was 14 or so"), seg(4, "s1", "Okay, 12.")], dm={"s0"})
    assert [r["number"] for r in rows] == [12, 14] and said_plainly("Okay, 12.") and not said_plainly("I think it was 14 or so")


def test_the_window_shows_them_on_request(app, monkeypatch):   # noqa: F811
    d = _dialog([seg(1, "s1", "Hello.")])
    base = {"end": 21.0, "edit_id": "e1", "why": "after an ask for a roll", "score": 1, "reviewed": False, "probably": "", "trigger_text": ""}
    rows = [{**base, **cand("15.", 15), "key": "a", "less": ""}, {**base, **cand("plus five", 5), "key": "b", "less": "a modifier"}]
    monkeypatch.setattr(d, "_possible_list", lambda: rows)
    win = rfd.PossibleRollsDialog(d); win.show(); app.processEvents()
    assert [c["key"] for c in win.items] == ["a"] and win.less_btn.text() == "Show 1 less likely" and "1 less likely not shown" in win.count.text()
    win.less_btn.click(); assert [c["key"] for c in win.items] == ["a", "b"] and win.table.item(1, 5).text().startswith("Less likely: a modifier;") and "Hide" in win.less_btn.text()
    win.less_btn.click(); assert win.table.rowCount() == 1
    rows.pop(); win.refill(); assert win.less_btn.isHidden() and win.minimumSizeHint().width() <= 1250
    win.close(); d.close()


def test_the_list_marks_them_and_puts_them_last(app):   # noqa: F811
    d = _dialog([seg(0, "s0", "Roll me a stealth check."), seg(3, "s1", "There are 12 goblins here."), seg(5, "s1", "I have 9 or so")])
    got = [(c["number"], c["less"]) for c in d._possible_list()]; d.close()
    assert [x for x in got if x[1]] == got[-sum(bool(x[1]) for x in got) or len(got):] and ("a number of something" in {x[1] for x in got} or got == [])
