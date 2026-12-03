"""v2.58: roll finder fixes from hand-checked Witchlight stretches (made-up names and lines)."""
from app import roll_finder as rf
from app import roll_eval


def segs(*lines):
    """(start, speaker, text) -> transcript segments."""
    return [{"start": float(t), "end": float(t) + 1.0, "speaker_id": sp, "text": tx, "_edit_id": f"e{i}"}
            for i, (t, sp, tx) in enumerate(lines)]


def events(*lines, dm=("DM",)):
    return rf.find_rolls(segs(*lines), dm=dm)


def d20s(e):
    return [r for r in e["results"] if r["kind"] == "d20"]


# ---- numbers said in new ways ---------------------------------------------------------------------------------------

def test_trailing_plus_keeps_the_total():
    assert [r["total"] for r in rf.read_results("Right, that's a 19+.")] == [19]
    assert [r["total"] for r in rf.read_results("that's a 12 plus 5")] == [17]   # a bonus said is still added


def test_number_word_before_a_number():
    assert [r["total"] for r in rf.read_results("Number sixteen.")] == [16]
    assert rf.read_results("Number three.") == []   # a low "number three" is more often a map token


# ---- the DM's attacks ------------------------------------------------------------------------------------------------

def test_dm_number_answered_it_hits_is_an_attack_on_whoever_answers():
    ev = events((10, "DM", "Next up is the archer."), (14, "DM", "Right, that's a 19+."), (16, "P1", "It hits. It hits."),
                (20, "DM", "Nine damage."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert atk and d20s(atk[0])[0]["total"] == 19
    assert atk[0]["target_sid"] == "P1" and atk[0]["target_guess"]


def test_tries_to_shoot_you_then_the_reply_picks_the_target():
    ev = events((10, "DM", "He pulls his bow, looks at you, and tries to shoot you."), (13, "P2", "Is that a concentration one?"),
                (30, "DM", "Right, that's a 19+."), (32, "P1", "It hits."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert len(atk) == 1 and d20s(atk[0])[0]["total"] == 19
    assert atk[0]["target_sid"] == "P1"   # the one who answered "It hits", not the first to speak


def test_number_then_plus_on_the_next_line_is_one_roll():
    ev = events((10, "DM", "Number sixteen."), (12, "P1", "That meets..."), (12.7, "DM", "Plus five."), (13.5, "P1", "Well then, yes."))
    atk = [e for e in ev if e["check"][0] == "dm_attack"]
    assert atk and [r["total"] for r in d20s(atk[0])] == [21]
    assert atk[0]["target_sid"] == "P1"


def test_initiative_plus_is_not_joined():
    ev = events((5, "DM", "Roll initiative."), (8, "P1", "20."), (9, "P1", "Plus 5."))
    ini = [e for e in ev if e["check"][0] == "initiative"][0]
    assert [r["total"] for r in d20s(ini)] == [20]


# ---- a player's own attack ------------------------------------------------------------------------------------------

def test_i_dont_think_i_hit_opens_an_attack_and_a_joke_nat_20_is_not_its_roll():
    lines = ((10, "P1", "I don't think I hit, because that is a 16."), (14, "DM", "Disadvantage on that? You have 16."),
             (15, "P1", "Oops, sorry, I didn't roll disadvantage."), (18, "P2", "That's a nat 20."),
             (22, "P1", "Uh, it's less."), (23, "DM", "Yeah, you miss."))
    ev = events(*lines)
    atk = [e for e in ev if e["check"][0] == "attack"]
    assert len(atk) == 1 and [r["total"] for r in d20s(atk[0])] == [16]
    assert not any(r.get("nat") for e in ev for r in e["results"])
    assert rf.detect_outcome(atk[0], segs(*lines))[0] == "fail"


def test_hit_one_with_the_trident_then_a_bare_number_and_six_plus():
    ev = events((5, "P2", "I think it's 3D6."), (11, "P1", "It's 1D10."), (17, "P1", "I'm going to hit one with the trident."),
                (24, "P1", "16?"), (25, "DM", "Hits it"), (29, "P1", "D8 isn't it?"), (32, "P1", "Uh, six plus..."))
    atk = [e for e in ev if e["check"][0] == "attack"]
    assert atk and [r["total"] for r in d20s(atk[0])] == [16]   # not the total of the 1D10 said before
    open_dmg = [r for r in atk[0]["results"] if r.get("open_bonus")]
    assert open_dmg and open_dmg[0]["faces"] == [6] and open_dmg[0]["total"] is None


def test_worked_out_damage_uses_the_one_sheet_bonus():
    r = {"kind": "damage", "faces": [6], "total": None, "open_bonus": True}
    out = rf.worked_out_damage(r, {"damage": [{"name": "Trident", "dice": "1d6", "bonus": 3}]})
    assert out["total"] == 9 and "Trident" in out["worked_out"]
    two = {"damage": [{"name": "Trident", "dice": "1d6", "bonus": 3}, {"name": "Dagger", "dice": "1d4", "bonus": 1}]}
    assert rf.worked_out_damage(r, two)["total"] is None   # two different bonuses: left for you


def test_hit_with_no_number_said():
    ev = events((10, "P1", "It does 1d6 plus 4. I'm throwing a stone."), (18, "P2", "That hits."), (20, "DM", "He's dead."))
    atk = [e for e in ev if e["check"][0] == "attack"]
    assert atk
    hit = d20s(atk[0])[0]
    assert hit["unsaid"] and hit["total"] is None and hit["speaker"] == "P1" and hit["said_by"] == "P2"


def test_damage_taken_total_is_not_a_hit_with_no_number():
    ev = events((10, "P1", "Minus like three damage to me."), (14, "DM", "An attack that hits."))
    assert not any(e["check"][0] == "attack" for e in ev)


# ---- healing --------------------------------------------------------------------------------------------------------

def test_healing_after_healing_talk():
    ev = events((10, "P2", "Can anyone heal him?"), (30, "P3", "Just on the side."), (31, "P3", "You get nine."),
                (33, "P2", "Thanks, you didn't have to."))
    heal = [e for e in ev if e["check"][0] == "healing"]
    assert len(heal) == 1 and heal[0]["results"][0]["total"] == 9 and heal[0]["asked_by"] == "P3"


def test_you_get_without_healing_talk_is_not_healing():
    assert not any(e["check"][0] == "healing" for e in events((10, "DM", "You get nine gold pieces."), (12, "DM", "You get nine.")))


def test_healing_said_again_is_one_row():
    ev = events((10, "P1", "So I heal for 12."), (15, "P2", "You got that 12 healing."), (18, "P1", "I did get 12 healing."))
    assert len([e for e in ev if e["check"][0] == "healing"]) == 1


def test_healing_is_not_a_save_result():
    ev = events((10, "P1", "The two goblins need to make a con save."), (14, "DM", "Nine."), (18, "P1", "Plus four, so I heal for twelve."))
    save = [e for e in ev if e["check"][0] == "save"][0]
    assert 12 not in [r["total"] for r in save["results"]]
    assert any(e["check"][0] == "healing" for e in ev)


def test_healing_counts_as_healing_done():
    rows = [{"kind": "healing", "character": "Mira", "total": 9}]
    assert rf.session_stats(rows)["Mira"]["healing_done"] == 9
    assert roll_eval.answer_family("healing") == roll_eval.row_family({"kind": "healing", "check": ("healing", None)}) == "healing"


# ---- death saves ----------------------------------------------------------------------------------------------------

def test_death_save_is_one_roll_and_would_have_is_not_a_roll():
    ev = events((10, "DM", "Robin, give me a death save."), (29, "DM", "She got a Nat 20, would have got up."),
                (49, "DM", "He comes round. He's got two deep cuts in his arm."),
                (89, "DM", "If I had hit her again, she woulda rolled a 20 and got up anyway."))
    death = [e for e in ev if e["check"][0] == "death"]
    assert len(death) == 1 and [r.get("nat") for r in death[0]["results"]] == [20]
    assert not any(e["check"][0] == "unknown" for e in ev)


def test_death_save_behind_the_screen_decided_later():
    ask = {"start": 10.0, "results": [], "check": ("death", None)}
    up = segs((40, "DM", "Next up is the goblin."), (300, "P1", "Wait, I'm up!"))
    assert rf.death_save_later(ask, up)[0] == "pass"
    healed = segs((60, "P2", "I cast Healing Word on him."), (70, "P1", "I'm up."))
    assert rf.death_save_later(ask, healed) is None   # up because of the healing, not the save
    dead = segs((200, "DM", "You die."))
    assert rf.death_save_later(ask, dead)[0] == "fail"
    nxt = segs((100, "DM", "Give me another death save."), (120, "P1", "I'm up."))
    assert rf.death_save_later(ask, nxt) is None   # the next save stops the search
