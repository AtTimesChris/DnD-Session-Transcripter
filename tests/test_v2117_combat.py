"""v2.117: Combat and Fights: kills chosen on a repeated number, and damage dealt the same as in Stats. Made-up names."""
import random

from app.fight_log import fight_details
from app.roll_finder import combat_log, enemy_tally, session_stats


def r(kind, t, who, **more):
    return {"kind": kind, "key": f"{kind}{t}", "start": float(t), "character": who, "player": "", "role": "Player", "check_kind": "attack" if kind == "roll" else "damage", "outcome": "", "total": None, "nat": None,
            "damage": None, "vs": "", "effect": "", "text": "", **more}


FIGHT = [r("roll", 10, "Mira", total=17, outcome="pass", vs="Grik"), r("damage", 12, "Mira", damage=9, vs="Grik"), r("damage_repeat", 14, "Mira", damage=9, vs="Grik", effect="killed"),
         r("roll", 20, "Tov", total=15, outcome="pass", vs="Ogre"), r("damage", 22, "Tov", damage=6, vs="Ogre"), r("roll", 30, "Tov", total=18, outcome="pass", vs="Ogre", effect="killed")]


def test_a_kill_chosen_on_a_repeated_number_is_a_kill():
    (f,) = fight_details(FIGHT, party=["Mira", "Tov"]); assert [(k["who"], k["target"], k["sure"]) for k in f["kills"]] == [("Mira", "Grik", True), ("Tov", "Ogre", True)]
    assert dict(f["dealt"]) == {"Mira": 9, "Tov": 6}                                    # its number does not count again
    grik = next(e for e in enemy_tally(FIGHT) if e["target"] == "Grik"); assert (grik["damage"], grik["killed_by"], grik["killed_at"]) == (9, "Mira", 14.0)
    assert session_stats(FIGHT)["Mira"]["kills"] == 1 and len(combat_log(FIGHT)["kills"]) == 2


def test_damage_dealt_is_the_same_in_combat_and_stats():
    rng = random.Random(4); rows = []
    for t in range(120):
        dm = rng.random() < .3; rows.append(r(rng.choice(["damage", "damage", "damage_repeat", "roll", "ignored"]), t, "Robin" if dm else rng.choice(["Mira", "Tov", ""]), damage=rng.randint(1, 20), role="DM" if dm else "Player",
                                              vs=rng.choice(["", "Grik"])))
    log = {}
    for (who, _to), n in combat_log(rows)["damage_by_target"].items(): log[who] = log.get(who, 0) + n
    assert log == {w: s["damage_dealt"] for w, s in session_stats(rows).items() if s["damage_dealt"]} and "Robin" not in log and "(not set)" in log
