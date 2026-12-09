"""v2.78: mishearing flags, map-token labels, typed damage, hit points said aloud, a folder per person on one ask.
Made-up names only."""
import os
import sys

import pytest

from app.roll_finder import misheard_words, read_results, token_labels
from app.hp_said import hp_in, hp_lines, hp_readings

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_misheard_roll_words_are_flagged_only():
    assert misheard_words("Not 20! Wow.") == ["“not 20” may be “nat 20”"]
    assert misheard_words("I got a for") == ["“for” may be “four”"]
    assert misheard_words("That's two hit") == ["“two hit” may be “to hit”"]
    assert misheard_words("I rolled an ate") == ["“ate” may be “eight”"]
    assert misheard_words("I went for the door and not one of them saw.") == []


def test_map_token_labels_are_never_roll_totals():
    assert [l for _a, _b, l in token_labels("I attack bunny three, 19 to hit")] == ["bunny three"]
    assert [r["total"] for r in read_results("I attack bunny three, 19 to hit")] == [19]
    assert [r["total"] for r in read_results("Goblin 3.")] == []
    assert [l for _a, _b, l in token_labels("I move to H4")] == ["H4"]
    assert token_labels("I roll a d4 and a 4") == []


def test_typed_damage_and_damage_said_without_the_word():
    assert [(r["kind"], r["total"], r.get("type")) for r in read_results("That is 13 lightning.")] == [("damage", 13, "lightning")]
    assert [(r["kind"], r["total"]) for r in read_results("12 points on the sniper")] == [("damage", 12)]
    assert [(r["kind"], r["total"], r.get("type")) for r in read_results("9 piercing damage")] == [("damage", 9, "piercing")]
    assert [(r["kind"], r["total"]) for r in read_results("Fire bolt, 15 to hit")] == [("d20", 15)]


def test_hit_points_said_aloud_one_line_per_character():
    assert hp_in("I'm on 12 HP now.") == 12 and hp_in("I have seventeen hit points") == 17
    assert hp_in("I'm back to full") == "full" and hp_in("down to 3 hit points") == 3
    assert hp_in("It had 10 health left.") is None and hp_in("Heal me back to full") is None
    assert hp_in("I'm on 12.") is None   # no HP word: too often something else
    segs = [{"start": 60.0, "speaker_id": "S1", "text": "I'm on 12 HP."}, {"start": 200.0, "speaker_id": "S1", "text": "Down to 3 hit points."},
            {"start": 90.0, "speaker_id": "DM", "text": "You're on 5 HP."}]
    r = hp_readings(segs, lambda sid: {"S1": "Mira"}.get(sid, ""))
    assert hp_lines(r, lambda t: f"{int(t)}s") == ["- **Mira**: 12 at 60s → 3 at 200s"]


def test_two_people_on_one_ask_get_a_folder_each_inside_the_check_folder(app):
    from test_v261_folders import _dialog, DM
    d = _dialog([(DM, "Robin and Sam, both of you make a Constitution saving throw."), ("s1", "I got a 14."),
                 ("s2", "I got a 9."), (DM, "Robin you hold it down, Sam you are sick.")])
    head = next(x for x in d.all_rows if x["key"].startswith("scene|"))
    people = [x for x in d.all_rows if x["key"].startswith("person|")]
    assert head["text"] == "CON save (2 people)" and {p["who"] for p in people} == {"Mira", "Tov"}
    assert all(d._parent[p["key"]] == head["key"] for p in people)
    for x in d.all_rows:
        if x["type"] == "roll":
            assert d._parent[x["key"]].startswith("person|") and d._depth(x["key"]) == 2
    assert [r["kind"] for r in d.log_rows()] == ["roll", "roll"]   # only how they are shown: both still count
    d._expanded = set(); d._apply_groups()
    assert all(d._hidden(p["key"]) for p in people)
    d._expanded = {head["key"]}; d._apply_groups()
    assert not d._hidden(people[0]["key"]) and d._hidden(next(x["key"] for x in d.all_rows if x["type"] == "roll"))
    d.close()
