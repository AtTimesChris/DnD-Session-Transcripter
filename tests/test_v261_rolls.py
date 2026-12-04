"""v2.61: roll finder detection fixes from the v2.60 screen tests (made-up names and lines)."""
from app import roll_finder as rf


def segs(*lines):
    """(start, speaker, text) -> transcript segments."""
    return [{"start": float(t), "end": float(t) + 1.0, "speaker_id": sp, "text": tx, "_edit_id": f"e{i}"}
            for i, (t, sp, tx) in enumerate(lines)]


def events(*lines, dm=("DM",)):
    return rf.find_rolls(segs(*lines), dm=dm)


def d20s(e):
    return [r for r in e["results"] if r["kind"] == "d20"]


def damage(e):
    return [r for r in e["results"] if r["kind"] == "damage"]


def test_counting_dice_is_not_a_roll():
    # "that's one D6, that's two D6, that's three D6": gathering dice, not totals of 1, 2 and 3
    found = rf.read_results("So that's one D6, that's two D6, that's three D6 now.")
    assert not [r for r in found if r["kind"] == "d20"]
    dmg = [r for r in found if r["kind"] == "damage"]
    assert len(dmg) == 1 and dmg[0]["dice"] == [(3, 6)]


def test_total_said_again_after_the_damage_is_damage_not_an_attack():
    ev = events((10, "P1", "I attack the bandit with my sword."), (12, "P1", "Seventeen plus five."), (14, "DM", "That'll hit."),
                (16, "P1", "So that's 3d6 plus three."), (20, "P1", "Six, six and three."), (22, "DM", "That makes 18."),
                (30, "DM", "18?"))
    atk = ev[0]
    assert [r["total"] for r in d20s(atk)] == [22]
    assert [r["total"] for r in damage(atk) if r["total"] is not None] == [18, 18, 18]   # the dice, then said twice (the last one counts)


def test_plain_number_after_it_hits_is_the_damage():
    ev = events((8, "P1", "I attack the goblin."), (10, "P1", "16"), (11, "DM", "16 will hit"), (16, "P1", "6"), (18, "P1", "Oh plus 3"), (19, "P2", "9"),
                (20, "P1", "9"))
    atk = [e for e in ev if e["start"] == 10][0]
    assert [r["total"] for r in d20s(atk)] == [16]
    totals = [(r["total"], r["speaker"]) for r in damage(atk)]
    assert (6, "P1") in totals and (9, "P1") in totals   # P2 saying the 9 is P1's damage read out, not P2's roll
    assert not any(e["start"] == 19 for e in ev)


def test_coming_for_you_is_the_dms_attack():
    ev = events((10, "DM", "Okay, Mira, they're all coming for you."), (12, "DM", "That's going to be an 18."),
                (20, "DM", "You took four bludgeoning damage."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert atk and [r["total"] for r in d20s(atk[0])] == [18]


def test_dms_number_then_damage_taken_is_an_attack():
    ev = events((10, "DM", "Right."), (12, "DM", "That's going to be a 17."), (22, "DM", "You take six slashing damage."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert atk and [r["total"] for r in d20s(atk[0])] == [17]


def test_dms_number_answered_shield_is_an_attack_even_after_damage_talk():
    ev = events((10, "DM", "You took two bludgeoning damage."), (11, "P2", "You deserve that two bludgeoning damage."),
                (40, "DM", "That's a 23."), (42, "P2", "Nah, shield."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert atk and [r["total"] for r in d20s(atk[0])] == [23]
    assert atk[0]["target_sid"] == "P2"
    assert not [e for e in ev if e["check"][0] == "damage" and any(r.get("total") == 23 for r in e["results"])]


def test_a_player_repeating_the_damage_taken_is_not_their_damage():
    ev = events((10, "DM", "You took two bludgeoning damage."), (11, "P2", "You deserve that two bludgeoning damage."))
    assert not [e for e in ev if e["asked_by"] == "P2"]


def test_attack_context_reaches_the_declared_weapon_30_s_back():
    ev = events((10, "P1", "I'm going to booming blade with my short sword."), (15, "P1", "I'm going to stab him, hopefully."),
                (24, "P1", "Seventeen plus five."))
    atk = [e for e in ev if d20s(e)][0]
    assert "short sword" in atk["context"]
