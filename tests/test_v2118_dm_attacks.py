"""v2.118: which numbers of the DM are attacks, an attack added by hand, and rounds that are no re-rolls. Made-up names and lines."""
import pytest

from app.roll_finder import dm_attacks_counted, reroll_rows
from test_v2113_whose_number import row


def atk(key, t, total=None, text="", **res):
    more = {k: res.pop(k) for k in ("manual", "added") if k in res}
    x = row(key, t, "Mira", total, text or f"{total}.", check="dm_attack", manual=bool(more.get("manual")), event={"added_key": "added|1"} if more.get("added") else {}); x["result"].update(res, said=f"{total}" if total is not None else text)
    return x


counted = lambda *rows, **more: sorted(dm_attacks_counted(list(rows), **more))


def test_two_attacks_in_one_stretch():
    assert counted(atk("a", 10, text="it's going to swing at you with a nat 1", nat=1, die=1), atk("b", 39, 21, "swing at you with an 18, so 21", die=18, bonus=3)) == ["a", "b"]
    assert counted(atk("a", 10, 19, "We'll be 19 to hit, and 12 plus 4, 16", to_hit=True), atk("b", 10, 16, "We'll be 19 to hit, and 12 plus 4, 16", die=12, bonus=4)) == ["a", "b"]
    assert counted(atk("a", 10, 23, "It's going to be a 23."), atk("b", 31, 21, "21 for you."), damages=[(18.0, 7)]) == ["a", "b"]


def test_one_attack_said_twice_or_corrected_is_one():
    assert counted(atk("a", 10, 14, "14?"), atk("b", 12, 15, "15.")) == ["b"]
    assert counted(atk("a", 10, 21, die=16, bonus=5), atk("b", 14, 21, "21.")) == ["a"]
    assert counted(atk("a", 10, 21, die=16, bonus=5), atk("b", 33, 4, "Four."), damages=[(32.9, 4)]) == ["a"]      # the damage said again
    assert counted(atk("a", 10, 25, "19 plus 6 to hit, and that's 7, 11 damage", die=19, bonus=6), atk("b", 10, 7, "19 plus 6 to hit, and that's 7, 11 damage")) == ["a"]


def test_what_you_set_or_added():
    assert counted(atk("a", 10, 14, manual=True), atk("b", 12, 21, die=16, bonus=5)) == ["a"]
    assert counted(atk("a", 10, 15), mine=[10.6]) == [] and counted(atk("mine", 10.6, 15, added=True), mine=[10.6]) == ["mine"]
    assert counted(atk("a", 10, 23), atk("b", 31, 21, "21 to hit you", to_hit=True), mine=[31.2]) == ["a"]           # only the one on that line is yours


def test_an_attack_without_a_number_is_one():
    x = atk("a", 10); x["result"] = None; assert counted(x) == ["a"]


@pytest.mark.parametrize("between, again", [([], True), (["Tov"], True), (["Tov", "Kim"], False)])
def test_a_round_of_everybody_is_no_reroll(between, again):
    rows = [row("a", 10, "Mira", 16, "Sixteen.", check="save"), *(row(f"o{n}", 12 + n, w, 9 + n, "9.", check="save") for n, w in enumerate(between)), row("b", 30, "Mira", 12, "Twelve.", check="save")]
    got = reroll_rows(rows, [{"start": 20.0, "text": "We're rolling again?"}]); assert ("a" in got) is again
