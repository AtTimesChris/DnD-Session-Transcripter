"""v2.84, roll finder part B: healing, hit points and fights. Made-up lines and names."""
import pytest

from app import fight_log as fl
from app import roll_hints as rh
from app.roll_finder import combat_log, healing_said, session_stats
from app.stats_more import dm_targets, fights, healing_by_source
from test_v263_manual import DM, _dialog, seg
from test_v264_usability import app   # noqa: F401  (a fixture)

WHO = lambda sid: {"s1": "Mira", "s2": "Tov"}.get(sid, "")
clock = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"


def row(t, kind="roll", **k):
    return dict({"kind": kind, "start": float(t), "role": "Player", "character": "Mira", "check_kind": "attack"}, **k)


def hit(t, who="Mira", total=15, **k):
    return row(t, character=who, total=total, outcome="pass", **k)


def dmg(t, n, who="Mira", **k):
    return row(t, "damage", character=who, damage=n, check_kind="damage", **k)


def taken(t, n, who="Mira", **k):
    return {"kind": "taken", "start": float(t), "target": who, "amount": n, **k}


def heal(t, n, who="Tov", vs="Mira", **k):
    return row(t, "healing", character=who, vs=vs, total=n, check_kind="healing", **k)


FIGHT = [hit(100), dmg(105, 6), hit(130, "Tov"), dmg(135, 4, "Tov"), taken(150, 9)]


# ---- what the lines say ----
@pytest.mark.parametrize("text, sure", [("And the combat is over.", True), ("The fight's over.", True), ("When the fight is over we rest.", False),
                                        ("Is the fight over?", False), ("The combat is over?", False), ("It is over there.", False)])
def test_the_dm_says_a_fight_is_over(text, sure):
    assert bool(fl.fight_ends([seg(10, DM, text)], {DM})) is sure
    assert fl.fight_ends([seg(10, "s1", text)], {DM}) == []   # only the DM


def test_rounds_are_counted_once_and_only_from_the_dm():
    lines = [seg(10, DM, "New round."), seg(15, DM, "Top of the round."), seg(90, DM, "Round three, go."), seg(200, "s1", "Next round is mine."),
             seg(300, DM, "Another round of drinks!")]
    assert fl.round_marks(lines, {DM}) == [10.0, 90.0]


@pytest.mark.parametrize("text, what", [("It had 10 health left.", "10 hit points left"), ("It's only got 8 hp.", "8 hit points left"),
                                        ("It has one HP.", "1 hit point left"), ("Okay, I'm calling it dead.", "called dead"), ("It has ten arms.", None)])
def test_enemy_hit_points_said_by_the_dm(text, what):
    assert [w for _t, w in fl.enemy_words([seg(10, DM, text)], {DM})] == ([what] if what else [])
    assert fl.enemy_words([seg(10, "s1", text)], {DM}) == []


def test_temporary_hit_points_are_a_kind_of_their_own():
    assert fl.temporary_hp([seg(10, DM, "You get six temporary hit points."), seg(20, "s1", "Six temp HP."), seg(90, DM, "It is a temporary bridge.")]) == [(10.0, 6)]
    assert healing_said("You get 6 temporary hit points", "she heals you") is None
    assert healing_said("I heal you for 7") == 7


@pytest.mark.parametrize("text, after, what", [
    ("16 piercing damage, but I believe it's half the hit.", (), "half damage or resistance"), ("10 damage so half the fire", (), "half damage or resistance"),
    ("4 damage.", ("Tov, you resist, so it's 2.",), "half damage or resistance"), ("Take one damage.", ("No damage for that one.",), "no damage"),
    ("You resist, so it's 2.", (), ""), ("Four damage.", ("Do you take half damage?",), ""), ("Four damage.", ("Next up is Tov.",), "")])
def test_damage_said_to_be_less(text, after, what):
    assert rh.less_damage(text, after) == what


def test_where_healing_came_from_is_the_nearest_name():
    lines = rh.Lines([seg(10, "s2", "I could drink a healing potion."), seg(30, "s2", "No, I lay on hands."), seg(300, "s2", "Healing Word on Mira.")])
    assert rh.heal_source(40, lines)[0] == "Lay on Hands"
    assert rh.heal_source(302, lines)[0] == "Healing Word"
    assert rh.heal_source(200, lines) is None


# ---- fights ----
def test_a_fight_needs_three_numbers_and_stops_where_the_dm_said_so():
    assert len(fights(FIGHT)) == 1
    assert fights([hit(100), dmg(105, 6)]) == []                  # one blow
    assert fights([row(100), row(120), row(140), row(160)]) == []   # attack words without a number
    assert len(fights([row(100), row(120, check_kind="initiative")])) == 1   # initiative asked: a fight, also without numbers
    more = FIGHT + [hit(300), dmg(305, 5), hit(320), dmg(330, 5)]
    assert len(fights(more)) == 1 and len(fights(more, ends=[200])) == 2


def test_one_line_read_twice_is_one_hit():
    twice = [row(150, "dm_damage", damage=9, role="", check_kind="dm_attack", twice=True)]
    assert fights(FIGHT + twice)[0]["damage_taken"] == 9
    assert dict((w, d) for w, _n, _h, d in dm_targets(FIGHT + twice))["Mira"] == 9
    assert combat_log(FIGHT + twice)["damage_from"] == {("Mira", "(not set)"): 9}
    assert len(fl.damage_to(FIGHT + [taken(160, 9)], ["Mira"])) == 1   # the DM says the same number again


def details(rows, lines=(), **k):
    return fl.fight_details(rows, list(lines), {DM}, WHO, {"Mira": 20, "Tov": 30}, ["Mira", "Tov"], **k)


def test_details_of_a_fight():
    rows = FIGHT + [row(95, check_kind="initiative", total=17), dmg(180, 8, effect_suggest="killed", vs="Ogre"), taken(200, 11, effect="down"), heal(260, 5)]
    f, = details(rows, [seg(140, DM, "New round."), seg(285, DM, "The fight is over.")])
    assert f["order"] == [("Mira", 17)] and f["no_number"] == ["Tov"]
    assert f["rounds"] == 2 and f["end"] == 287.0 and f["dealt"] == [("Mira", 14), ("Tov", 4)]
    assert [(k["who"], k["target"], k["damage"], k["sure"]) for k in f["kills"]] == [("Mira", "Ogre", 8, False)]
    assert f["falls"][0]["who"] == "Mira" and f["falls"][0]["up"] == (260.0, "Tov", 5)
    assert f["hp"]["Mira"] == {"max": 20, "taken": 20, "healed": 5, "estimated": 0, "from": "the sheet's maximum", "low_at": 200.0, "left": 5}
    assert f["missed"] == []   # her fall is set
    text = fl.details_html(f, 1, clock)
    assert "suggested, not chosen yet" in text and "Tov (no number found)" in text and "healed by Tov for 5 at 4:20" in text and "A guide only" in text


def test_a_fall_that_is_not_set_is_only_flagged():
    f, = details(FIGHT + [taken(200, 12)])
    assert f["missed"] == [("Mira", 200.0)] and f["falls"] == []
    assert "no fall is set there" in fl.details_html(f, 1, clock)


def test_hit_points_said_and_a_long_rest_are_counted_from():
    rows = FIGHT + [heal(152, 4, estimated=True)]
    f, = details(rows, [seg(120, "s1", "I'm on 12 HP."), seg(140, "s2", "I want to have a long rest.")])
    assert (f["hp"]["Mira"]["left"], f["hp"]["Mira"]["from"], f["hp"]["Mira"]["estimated"]) == (7, "what was said", 4)
    assert "4 an estimate" in fl.details_html(f, 1, clock)
    later = [dict(r, start=r["start"] + 2000) for r in FIGHT]
    a, b = details(FIGHT + later, [seg(1000, DM, "You all take a long rest.")])
    assert a["hp"]["Mira"]["left"] == 11 and b["hp"]["Mira"] == dict(b["hp"]["Mira"], left=11, taken=9, **{"from": "a long rest"})


def test_a_death_save_asked_without_a_number_is_no_fall():
    f, = details(FIGHT + [row(170, check_kind="death", character="Tov", total=None, nat=None, outcome="")])
    assert f["falls"] == []


def test_a_named_event_is_the_fight_only_when_it_is_about_it():
    evening, brawl = {"id": 1, "start": 0, "end": 5000, "title": "At the inn"}, {"id": 2, "start": 90, "end": 160, "title": "The brawl"}
    assert details(FIGHT, events=[evening])[0]["title"] == ""
    assert details(FIGHT, events=[evening, brawl])[0]["title"] == "The brawl"


def test_a_contest_is_suggested_and_left_out_only_when_marked():
    game = [taken(100, 4), row(110, "dm_attack", total=12, role=""), taken(120, 5, "Tov"), dmg(130, 3)]
    said = [seg(40, DM, "Welcome to the pie eating contest!")]
    f, = details(game, said)
    assert f["maybe_contest"] and not f["contest"]
    assert not details(FIGHT, said)[0]["maybe_contest"]   # player attacks: a fight
    choice = {("fight|95", "contest"): "95-140", ("line:e1|0", "outcome"): "pass"}
    assert details(game, said, overrides=choice)[0]["contest"] == "fight|95"
    rows = fl.mark_contests([dict(r) for r in game] + [hit(900), row(125, check_kind="skill", total=14)], choice)
    stats = session_stats(rows)
    assert stats["Mira"]["damage_dealt"] == stats["Mira"]["damage_taken"] == 0
    assert stats["Mira"]["rolls"] == 2 and stats["Mira"]["attacks"] == 1   # the skill roll in the contest still counts
    assert fights(rows) == [] and combat_log(rows)["damage_from"] == {}


def test_healing_by_source_counts_everything():
    rows = [heal(1, 5, used="Goodberry"), heal(2, 7, used_suggest="Healing Word"), heal(3, 4, estimated=True)]
    assert healing_by_source(rows) == [("Healing Word?", 1, 7, 0), ("Goodberry", 1, 5, 0), ("Not known", 1, 4, 4)]


# ---- in the window ----
LINES = [seg(100, DM, "Mira, make an attack roll."), seg(104, "s1", "17 to hit."), seg(108, DM, "That hits, roll damage."), seg(112, "s1", "8 damage."),
         seg(130, DM, "Tov, attack roll please."), seg(134, "s2", "15 to hit."), seg(138, DM, "That hits, roll damage."), seg(142, "s2", "6 damage."),
         seg(150, DM, "Mira, you take 9 damage."), seg(170, "s2", "I lay on hands."), seg(180, "s2", "I heal you for 7.")]


def test_the_fights_tab_and_a_healing_source(app):
    choices = {}
    dlg = _dialog(LINES, choices)
    healing = next(x for x in dlg.all_rows if x["type"] == "roll" and x["kind"] == "healing")
    assert healing["used_suggest"] == "Lay on Hands" and "healing from Lay on Hands?" in healing["odd"] and not healing["used"]
    dlg._summary()
    win = dlg._summary_win
    assert len(win.fights) == 1 and win.fight_table.item(0, 0).text() == "Fight 1"
    assert "Damage dealt" in win.fight_page.toPlainText()
    before = dict(win.stats["Mira"])
    assert before["damage_dealt"] == 8 and choices == {}   # looking changes nothing
    win.fight_contest.click()
    win = dlg._summary_win
    assert win.stats["Mira"]["damage_dealt"] == 0 and win.stats["Mira"]["rolls"] == before["rolls"]
    assert win.fight_table.item(0, 0).text().endswith("(contest or game)") and win.fight_contest.text() == "It was a fight"
    win.fight_contest.click()
    assert choices == {} and dlg._summary_win.stats["Mira"] == before
    dlg._summary_win.close(); dlg.close()


def test_your_source_stays(app):
    dlg = _dialog(LINES)
    key = next(x["key"] for x in dlg.all_rows if x["type"] == "roll" and x["kind"] == "healing")
    dlg.close()
    dlg = _dialog(LINES, {(key, "used"): "Goodberry"})
    r = next(r for r in dlg.log_rows() if r["kind"] == "healing")
    assert (r["used"], r["used_suggest"]) == ("Goodberry", "")
    dlg.close()
