"""v2.55: one roll = one row (repeats folded and counted once), the DM counting down initiative, attack phrasings that
were missed ("6 to hit", "23 to hit me", "11, is that 16?"), each enemy's damage tally and its AC learned from the
table's hits and misses."""
import pytest
from PySide6.QtWidgets import QApplication

from app.roll_finder import (repeat_rows, read_results, read_damage, dice_faces, countdown_range, countdown_answer,
                             find_rolls, unasked_roll, enemy_tally, creature_ac_bounds, ac_guess, contributions)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _segs(lines, step=3.0, start=100.0):
    return [{"_edit_id": i + 1, "start": start + i * step, "end": start + 2 + i * step, "speaker_id": s, "text": t}
            for i, (s, t) in enumerate(lines)]


# ---------- one roll = one row ----------
def _r(key, t, kind="roll", check="attack", total=None, who="Mira", die=None, bonus=None, dice=None, speaker="p",
       outcome="", manual=False):
    res = None
    if total is not None or dice:
        res = {"total": total, "die": die, "bonus": bonus, "dice": dice or [], "speaker": speaker, "nat": None}
    return {"type": "roll", "key": key, "start": t, "kind": kind, "check": (check, None), "result": res,
            "character": who, "player": "", "dm_attack": False, "manual": manual, "outcome": outcome}


def test_the_same_total_said_again_is_one_roll():
    rows = [_r("a", 10, "damage", "damage", 23), _r("b", 40, "damage", "damage", 23, speaker="d")]   # "you did 23?"
    fold, unc = repeat_rows(rows)
    assert fold == {"b": "a"} and unc == {"b"}
    # credited to someone else: only a bare total straight after
    rows = [_r("a", 10, "damage", "damage", 9, who="Pat", speaker="d"), _r("b", 12, "damage", "damage", 9, who="Ivy")]
    assert repeat_rows(rows)[0] == {"b": "a"}
    rows = [_r("a", 10, "damage", "damage", 9, who="Pat"), _r("b", 45, "damage", "damage", 9, who="Ivy")]
    assert repeat_rows(rows)[0] == {}   # half a minute later: two people's damage


def test_two_attacks_with_the_same_total_stay_two_rows():
    rows = [_r("a", 10, total=15, die=10, bonus=5), _r("b", 25, total=15, die=10, bonus=5)]
    assert repeat_rows(rows) == ({}, set())
    rows = [_r("a", 10, total=20, die=17, bonus=3), _r("b", 25, total=20)]   # "got 20": a bare total said again
    assert repeat_rows(rows)[0] == {"b": "a"}


def test_dice_then_their_total_and_dice_named_twice():
    rows = [_r("a", 10, "damage", "damage", dice=[(1, 8)]), _r("b", 30, "damage", "damage", 9)]
    fold, unc = repeat_rows(rows)
    assert fold == {"b": "a"} and unc == {"a"}   # shown under the dice, counted on the total
    rows = [_r("a", 10, "damage", "damage", dice=[(2, 4)], who="Ivy"), _r("b", 11, "damage", "damage", dice=[(2, 4)], who="Pat")]
    assert repeat_rows(rows) == ({"b": "a"}, {"b"})


def test_an_ask_folds_under_its_number_unless_you_set_it():
    rows = [_r("ask", 10, check="skill"), _r("n", 20, check="skill", total=14)]
    assert repeat_rows(rows) == ({"ask": "n"}, {"ask"})
    rows = [_r("ask", 10, check="skill", outcome="fail", manual=True), _r("n", 20, check="skill", total=14)]
    assert repeat_rows(rows) == ({}, set())
    rows = [_r("ask", 10, check="save"), _r("n", 20, check="skill", total=14)]   # another kind of roll
    assert repeat_rows(rows) == ({}, set())


def test_repeats_are_not_counted_in_the_stats():
    assert contributions({"kind": "roll_repeat", "character": "Mira", "outcome": "pass"}) == []
    assert contributions({"kind": "damage_repeat", "character": "Mira", "damage": 9}) == []


# ---------- dice ----------
def test_and_four_is_not_a_d4_and_dice_faces_with_the_bonus_said():
    assert read_damage("4 and 4") == [] and read_damage("I rolled 10") == []
    assert read_damage("2d4 and 1d6")[0]["dice"] == [(2, 4)]
    assert dice_faces("4 and 4, it's ok", [(2, 4)]) == [4, 4]
    assert dice_faces("5, 5, 3, 3", [(3, 6)], bonus=3) == [5, 5, 3]
    assert dice_faces("5, 5, 3, 4", [(3, 6)], bonus=3) is None


# ---------- initiative count-down ----------
def test_countdown_lines_and_answers():
    assert countdown_range("Okay, so it's about 20 to 25.") == (20, 25)
    assert countdown_range("Ten to fifteens?") == (10, 15)
    assert countdown_range("Anyone above 15?") == (16, 40)
    assert countdown_range("between 5 and 10 feet") is None
    assert countdown_answer("Me fifteen.") == [15]
    assert countdown_answer("Eight on me, and seven on my bat.") == [8, 7]
    assert countdown_answer("You, 15.") == []            # someone else's number
    assert countdown_answer("I attack the goblin for 12") == []


def test_the_dm_counting_down_initiative_gives_each_answer_a_row():
    segs = _segs([("d", "Roll initiative, everyone."), ("p1", "Oh no."), ("d", "Okay, 20 to 25?"), ("p1", "21."),
                  ("d", "15 to 20s?"), ("p2", "Me fifteen."), ("d", "Ten to fifteens?"), ("d", "Five to tens?"),
                  ("p3", "Eight on me, and seven on my bat."), ("p2", "You, 15.")], step=40.0 / 3)
    ev = find_rolls(segs, dm={"d"})
    assert sum(1 for e in ev if e.get("countdown")) == 1
    got = sorted((r["speaker"], r["total"]) for e in ev if e["check"][0] == "initiative" for r in e["results"])
    assert got == [("p1", 21), ("p2", 15), ("p3", 7), ("p3", 8)]   # "21." is in the ask's own row; the rest in the count-down


def test_countdown_without_a_dm_set_and_unknown_rolls_inside_it():
    segs = _segs([("a", "Okay, we're going for the old 20-25."), ("b", "Nope."), ("a", "15 to 20s?"), ("a", "10 to 15s?"),
                  ("c", "I rolled a 12.")], step=4.0)
    ev = find_rolls(segs, dm=set())
    rolled = [e for e in ev if any(r["total"] == 12 for r in e["results"])]
    assert rolled and rolled[0]["check"] == ("initiative", None)


# ---------- attack phrasings ----------
def test_to_hit_and_is_that():
    r = read_results("Just to hit d6, oh, 6 to hit, which, she's giving me the help action")
    assert any(x["kind"] == "d20" and x["total"] == 6 and x["to_hit"] for x in r)
    assert unasked_roll("6 to hit") == ("attack", None)
    assert read_results("You need a 15 to hit.") == []
    assert read_results("We can bring out one to hit") == []
    assert [x for x in read_results("It does an average of 8 damage a hit and +8 to hit.") if x.get("to_hit")] == []
    x = read_results("11, isn't that 16?")[0]
    assert (x["die"], x["bonus"], x["total"]) == (11, 5, 16)
    assert read_results("It's going to be a 23.")[0]["total"] == 23


def test_the_dms_number_said_back_by_the_one_attacked():
    segs = _segs([("d", "And it's going to try to attack you."), ("p", "Okay."), ("p", "23 to hit me."),
                  ("p", "That's a hit."), ("d", "It's going to deal 7 damage.")])
    e = [e for e in find_rolls(segs, dm={"d"}) if e["check"][0] == "dm_attack"][0]
    d20 = [r for r in e["results"] if r["kind"] == "d20"]
    assert d20 and d20[0]["total"] == 23 and d20[0]["restated"]


def test_a_to_hit_number_during_damage_is_not_damage():
    segs = _segs([("p", "2d6 plus 3."), ("d", "So the shark comes down on you, with a 12 to hit.")])
    for e in find_rolls(segs, dm={"d"}):
        assert not any(r["kind"] == "damage" and r.get("total") == 12 for r in e["results"])


# ---------- enemies ----------
def _log(start, kind, who, vs, damage=None, total=None, outcome="", effect="", check_kind="attack", nat=None):
    return {"start": start, "kind": kind, "character": who, "vs": vs, "damage": damage, "total": total,
            "outcome": outcome, "effect": effect, "check_kind": check_kind, "nat": nat}


def test_enemy_tally_and_ac_from_the_table():
    rows = [_log(10, "roll", "Mira", "Goblin", total=17, outcome="pass"),
            _log(12, "damage", "Mira", "Goblin", damage=8, check_kind="damage"),
            _log(30, "roll", "Kit", "Goblin", total=12, outcome="fail"),
            _log(50, "roll", "Kit", "Goblin", total=15, outcome="pass"),
            _log(52, "damage", "Kit", "Goblin", damage=6, check_kind="damage", effect="killed"),
            _log(53, "damage_repeat", "Kit", "Goblin", damage=6, check_kind="damage"),
            _log(60, "roll", "Mira", "Wolf", total=20, outcome="pass", nat=20)]
    t = enemy_tally(rows)
    gob = t[0]
    assert (gob["target"], gob["damage"], gob["by"], gob["hits"], gob["misses"], gob["killed_by"]) == \
        ("Goblin", 14, {"Mira": 8, "Kit": 6}, 2, 1, "Kit")
    b = creature_ac_bounds(rows)
    assert (b["goblin"]["low"], b["goblin"]["high"]) == (13, 15) and not b["goblin"]["clash"]
    assert "wolf" not in b   # a natural 20 says nothing about AC
    assert ac_guess(b, "Goblin", 16)[0] == "pass" and ac_guess(b, "Goblin", 11)[0] == "fail"
    assert ac_guess(b, "Goblin", 14) == ("", "")   # between the bounds: not known
    clash = creature_ac_bounds(rows + [_log(70, "roll", "Ivy", "Goblin", total=16, outcome="fail")])["goblin"]
    assert clash["clash"] and ac_guess({"goblin": clash}, "Goblin", 18) == ("", "")


def test_the_roll_finder_guesses_from_the_ac_and_the_summary_lists_the_enemy(app):
    from app.roll_finder_dialog import RollContext, RollFinderDialog, SessionSummaryDialog
    from app.roll_finder import session_stats
    lines = []
    for n, said in (("17.", "That hits."), ("12.", "That misses."), ("18.", "Okay.")):
        lines += [("p", "I attack the goblin."), ("p", n), ("d", said)] + [("d", "So, moving on.")] * 20
    segs = _segs(lines, step=3.0)
    overrides = {}
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segs, dm={"d"}), "segments": segs, "taken": []},
        who=lambda sid: {"d": "Pat", "p": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "d" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "d" else ("Mira", None, ""), sheet_for=lambda c: (None, ""),
        people=lambda: ["Mira"], speakers=lambda: [("d", "Pat"), ("p", "Robin")], targets=lambda: ["Goblin"],
        overrides=lambda: dict(overrides),
        set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    d = RollFinderDialog(ctx, lambda s: f"00:{int(s) // 60:02d}:{int(s) % 60:02d}")
    attacks = [x for x in d.all_rows if x["check"][0] == "attack" and x.get("result")]
    assert [x["result"]["total"] for x in attacks] == [17, 12, 18]
    for x in attacks:
        d._set_choice(x["key"], "target", "Goblin")
    d._reload()
    last = [x for x in d.all_rows if x["check"][0] == "attack" and x.get("result")][-1]
    assert last["outcome"] == "pass" and not last["manual"] and "AC 13–17" in last["evidence"]
    rows = d.log_rows()
    s = SessionSummaryDialog(session_stats(rows), d, rows=rows, fmt_time=d.fmt_time)
    t = s.combat_list   # v2.59: a table (What, When, Who, Target / by, Details)
    cells = [[t.item(i, c).text() for c in range(t.columnCount())] for i in range(t.rowCount())]
    assert any(c[0] == "Enemy" and c[3] == "Goblin" and c[4] == "2 hit(s), 1 miss(es) on it · AC 13–17" for c in cells), cells
    s.close(); d.close()
