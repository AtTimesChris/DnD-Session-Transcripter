"""v2.83: roll finder: the DM confirms a number, "damage was N", who a DM-announced damage total is for, a creature's
attack on someone else, a spell named before an attack. Made-up names and lines only."""
from app.roll_finder import find_rolls, read_results

DM = {"D"}


def seg(i, t, text, sid):
    return {"_edit_id": i, "start": float(t), "end": float(t) + 1.5, "text": text, "speaker_id": sid}


def lines(*rows):
    return [seg(i, t, text, sid) for i, (t, sid, text) in enumerate(rows)]


def results(events):
    return [(e["check"][0], r["kind"], r.get("total"), r.get("speaker")) for e in events for r in e["results"]]


# ---- 1. the DM confirms a number ----
def test_dm_confirms_a_lone_number():
    ev = find_rolls(lines((100, "P1", "Ten."), (102, "D", "Ten, still hit."), (104, "P1", "Okay.")), dm=DM)
    assert ev and ev[0]["check"][0] == "attack"
    assert ev[0]["results"][0]["total"] == 10 and ev[0]["results"][0]["speaker"] == "P1"
    assert ev[0]["hit_said"] == 102


def test_dm_confirms_sum_form():
    ev = find_rolls(lines((100, "P1", "Seventeen."), (102, "D", "17 plus 5 will hit")), dm=DM)
    # the DM's own number is a different total: no confirmation, so no row started from the lone number
    assert not any(e["check"][0] == "attack" and e["results"][0]["speaker"] == "P1" for e in ev)


def test_lone_number_not_confirmed_stays_no_roll():
    # counter-example: no hit / miss word from the DM, or the DM says another number
    assert find_rolls(lines((100, "P1", "Ten."), (102, "D", "Ten feet away from the door.")), dm=DM) == []
    assert find_rolls(lines((100, "P1", "Ten."), (102, "D", "Twelve, it hits.")), dm=DM) == []
    # the DM answering later than six seconds is not a confirmation
    assert find_rolls(lines((100, "P1", "Ten."), (110, "D", "Ten, still hit.")), dm=DM) == []


# ---- 2. "my damage was seven" ----
def test_damage_was_seven_is_a_damage_roll_not_repeated():
    assert [(r["kind"], r["total"]) for r in read_results("My damage was seven.")] == [("damage", 7)]
    assert [(r["kind"], r["total"]) for r in read_results("The damage is 7")] == [("damage", 7)]
    ev = find_rolls(lines((100, "P1", "Ten."), (102, "D", "Ten, still hit."), (104, "P1", "My damage was seven."),
                          (106, "D", "Seven?"), (108, "D", "Okay, so you shoot it and do seven damage.")), dm=DM)
    dmg = [r for e in ev for r in e["results"] if r["kind"] == "damage"]
    assert dmg and all(r["total"] == 7 and r["speaker"] == "P1" for r in dmg[:2])
    assert not any(r["kind"] == "d20" and r["total"] == 7 for e in ev for r in e["results"])


def test_damage_word_not_followed_by_a_number_is_not_a_total():
    assert read_results("The damage was terrible.") == []
    assert [r for r in read_results("damage is 5 feet") if r["kind"] == "damage"] == []


# ---- 3. who a DM-announced damage total is for ----
def test_announced_damage_is_the_players_when_their_numbers_add_up():
    ev = find_rolls(lines((100, "P1", "I cast it at him. Nine plus three."), (103, "P1", "Eight plus three. Eleven?"),
                          (106, "D", "That's 21 points of damage.")), dm=DM)
    # 12 + 11 = 23 is not 21: stays the DM's
    dmg = [r for e in ev for r in e["results"] if r["kind"] == "damage"]
    assert dmg and dmg[0]["speaker"] == "D"
    ev = find_rolls(lines((100, "P1", "I cast it at him. Nine plus three."), (103, "P1", "Eight plus three. Eleven."),
                          (106, "D", "That's 23 points of damage.")), dm=DM)
    dmg = [r for e in ev for r in e["results"] if r["kind"] == "damage"]
    assert dmg and dmg[0]["total"] == 23 and dmg[0]["speaker"] == "P1" and dmg[0]["said_by"] == "D"


def test_damage_the_dm_says_a_creature_deals_stays_the_dms():
    ev = find_rolls(lines((100, "P1", "I cast it at him. Nine plus three."), (103, "P1", "Eight plus three. Eleven."),
                          (106, "D", "You take 23 points of damage.")), dm=DM)
    assert all(r["speaker"] != "P1" for e in ev for r in e["results"] if r["kind"] == "damage")


# ---- 4. a creature attacking someone else ----
def test_creature_attack_on_someone_else_is_the_dms_attack():
    ev = find_rolls(lines((100, "D", "The goblin is going to try and attack Pip."), (103, "D", "We'll be 19 to hit, so it hits."),
                          (106, "D", "That is 5 points of damage.")), dm=DM)
    assert ev and all(e["check"][0] == "dm_attack" for e in ev)
    # follow-up on an attack already open ("21 to hit you") also stays one dm_attack
    ev = find_rolls(lines((100, "D", "The wolf bites you."), (103, "P1", "What did it roll?"), (105, "D", "23.")), dm=DM)
    assert ev[0]["check"][0] == "dm_attack"


def test_to_hit_without_an_attack_on_another_stays_in_the_open_attack():
    # counter-example: nothing said about attacking someone else, so "19 to hit" goes on in the attack already open
    ev = find_rolls(lines((100, "D", "The goblin attacks you."), (103, "D", "12 to hit, it hits."), (112, "D", "And 19 to hit.")), dm=DM)
    assert len([e for e in ev if e["check"][0] == "dm_attack"]) == 1
    ev = find_rolls(lines((100, "D", "The goblin attacks you."), (103, "D", "12 to hit, it hits."),
                          (105, "D", "The other one is going to try and attack Pip."), (112, "D", "19 to hit.")), dm=DM)
    assert len([e for e in ev if e["check"][0] == "dm_attack"]) == 2


# ---- 5. a spell named before the attack ----
def test_spell_named_before_makes_a_spell_attack():
    ev = find_rolls(lines((100, "P1", "I cast fire bolt."), (110, "P1", "I don't think I hit, because that is a 14.")), dm=DM)
    assert ev[0]["check"][0] == "spell_attack"


def test_weapon_named_or_no_spell_stays_an_attack():
    ev = find_rolls(lines((100, "P1", "I swing my sword."), (110, "P1", "I don't think I hit, because that is a 14.")), dm=DM)
    assert ev[0]["check"][0] == "attack"
    ev = find_rolls(lines((100, "P1", "Fire bolt, then my sword."), (110, "P1", "I don't think I hit, because that is a 14.")), dm=DM)
    assert ev[0]["check"][0] == "attack"
    # a spell named by someone else, or more than 30 s ago
    ev = find_rolls(lines((100, "P2", "Fire bolt."), (110, "P1", "I don't think I hit, because that is a 14.")), dm=DM)
    assert ev[0]["check"][0] == "attack"
    ev = find_rolls(lines((100, "P1", "Fire bolt."), (140, "P1", "I don't think I hit, because that is a 14.")), dm=DM)
    assert ev[0]["check"][0] == "attack"
