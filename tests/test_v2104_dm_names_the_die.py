"""v2.104: the DM who says which die to roll ("1d10.") does not roll it: the player's number after it is the player's (made-up lines)."""
from app.roll_finder import find_rolls


def damage(*rows, dm=("DM",)):
    segs = [{"start": float(t), "end": t + 1.5, "speaker_id": who, "text": text, "_edit_id": str(k)} for k, (t, who, text) in enumerate(rows)]
    return [(r["speaker"], r["total"]) for e in find_rolls(segs, dm=set(dm)) for r in e["results"] if r["kind"] == "damage" and r.get("total") is not None]


ATTACK = [(0, "A", "I attack the goblin."), (3, "A", "11 plus 6. That'll hit."), (6, "DM", "Okay. Which one are you hitting?")]


def test_the_player_who_attacked_says_the_total():
    found = damage(*ATTACK, (8, "DM", "1d10 damage."), (12, "A", "That's a 10, yeah."))
    assert found and set(found) == {("A", 10)}


def test_a_player_who_names_the_die_keeps_the_total_the_dm_reads_out():
    assert ("A", 10) in damage(*ATTACK, (8, "A", "1d10 damage."), (12, "DM", "That's a 10."))


def test_the_dms_own_attack_stays_the_dms():
    found = damage((0, "DM", "The goblin attacks you. Does a 19 hit?"), (3, "A", "Yes."), (5, "DM", "1d10 damage."), (8, "DM", "That's a 10."))
    assert found and set(found) == {("DM", 10)}
