"""v2.114: natural 20s and 1s: talk of one is no roll, and one said again is one. Made-up names and lines."""
import pytest

from app.roll_finder import read_results, repeat_rows
from test_v2113_whose_number import is_dm, row

nats = lambda text: [r["nat"] for r in read_results(text) if r.get("nat")]


@pytest.mark.parametrize("text", ["I didn't get a nat 20", "I did not roll a natural 20.", "That's not a nat 20", "You need to roll for me a Nat 20 essentially here.", "Do I get nothing else for Nat 20?",
                                  "To be nice, Nat 20 doesn't always mean...", "You do imagine Nat 20s.", "I use my nat 20 too early", "A nat 1 always misses."])
def test_talk_of_one_is_no_roll(text):
    assert nats(text) == []


@pytest.mark.parametrize("text, n", [("Nat 20.", 20), ("I got a nat 20.", 20), ("It's going to swing at you with a nat 1.", 1), ("Yes! Natural twenty!", 20), ("Not 20.", None), ("No way, nat 20!", 20),
                                     ("I got a nat 20 but I don't know if it means anything", 20), ("He got a Nat 20 would have got up.", 20), ("Oh no, a nat 1", 1)])
def test_a_real_one_still_is(text, n):
    assert nats(text) == ([n] if n else nats(text))


def nat(key, start, who, text, n=20, check="unknown", **more):
    x = row(key, start, who, None, text, check=check, **more); x["result"].update(nat=n, die=n, nat_dice=more.get("dice", 1)); return x


def counted(*rows):
    return [x["key"] for x in rows if x["key"] not in repeat_rows(list(rows), is_dm)[1]]


def test_said_again_it_is_one():
    assert counted(nat("a", 10, "Mira", "Nat twenty."), nat("b", 11, "Mira", "Nat twenty? You pass.")) == ["a"]
    assert counted(nat("a", 10, "Mira", "Nat 20."), nat("b", 13, "Robin", "Nat 20.")) == ["a"] and counted(nat("a", 10, "Robin", "Nat 20."), nat("b", 13, "Mira", "Nat 20.")) == ["b"]
    assert counted(row("a", 10, "Mira", 20, "20."), nat("b", 12, "Mira", "A nat 20!")) == ["b"]          # the row that says natural stays


def test_two_of_them_stay_two():
    assert counted(nat("a", 10, "Mira", "Nat 20."), nat("b", 40, "Mira", "Nat 20.")) == ["a", "b"]
    assert counted(nat("a", 10, "Mira", "Nat 20."), nat("b", 15, "Mira", "Another nat 20!")) == ["a", "b"]
    assert counted(nat("a", 10, "Mira", "Nat 20.", check="initiative"), nat("b", 14, "Tov", "Nat 20.", check="initiative")) == ["a", "b"]
    assert counted(nat("a", 10, "Mira", "Nat 20."), nat("b", 14, "Tov", "I got a nat 20 as well.")) == ["a", "b"]
    assert counted(nat("a", 10, "Mira", "Nat 20."), nat("b", 14, "Mira", "Nat 1.", n=1)) == ["a", "b"]
