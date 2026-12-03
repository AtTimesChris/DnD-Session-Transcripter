import copy

from app.ddb_character import summarize, changes, ability_scores, armour_class


def character(**over):
    data = {"name": "Pip Thistle", "classes": [{"definition": {"name": "Fighter"}, "level": 3}],
            "race": {"fullName": "Halfling"},
            "stats": [{"id": i, "value": v} for i, v in zip(range(1, 7), (16, 14, 14, 10, 12, 8))],
            "bonusStats": [{"id": i, "value": None} for i in range(1, 7)],
            "overrideStats": [{"id": i, "value": None} for i in range(1, 7)],
            "baseHitPoints": 20, "bonusHitPoints": None, "overrideHitPoints": None, "removedHitPoints": 5, "temporaryHitPoints": 3,
            "modifiers": {"race": [{"type": "bonus", "subType": "dexterity-score", "value": 2}], "feat": [], "item": [], "class": []},
            "inventory": [{"equipped": True, "definition": {"id": 1, "name": "Chain Shirt", "armorClass": 13, "armorTypeId": 2}},
                          {"equipped": True, "definition": {"id": 2, "name": "Shield", "armorClass": 2, "armorTypeId": 4}},
                          {"equipped": False, "definition": {"id": 3, "name": "Plate", "armorClass": 18, "armorTypeId": 3}}],
            "spells": {}, "classSpells": [{"spells": [{"definition": {"name": "Shield"}}]}], "customItems": [], "feats": []}
    data.update(over)
    return {"data": data}


def test_scores_hp_and_ac():
    s = summarize(character())
    assert s["scores"]["DEX"] == 16 and s["scores"]["CON"] == 14
    assert (s["hp_max"], s["hp_current"], s["hp_temp"]) == (26, 21, 3)        # 20 + CON +2 x 3, minus 5 taken
    assert s["ac_estimate"] == 17                                            # chain shirt 13 + DEX (max 2) + shield 2
    assert s["level"] == 3 and s["classes"] == "Fighter 3" and s["race"] == "Halfling"


def test_unarmoured_defence_bonus_and_override_hp():
    data = character(overrideHitPoints=40)["data"]
    data["inventory"] = []
    data["modifiers"]["class"] = [{"type": "bonus", "subType": "unarmored-armor-class", "statId": 3},
                                  {"type": "bonus", "subType": "armor-class", "value": 1, "componentId": 99}]
    s = summarize({"data": data})
    assert s["hp_max"] == 40 and s["ac_estimate"] == 10 + 3 + 2 + 1


def test_changes_between_refreshes():
    old = summarize(character())
    newer = character()
    newer["data"]["classes"][0]["level"] = 4
    newer["data"]["classSpells"][0]["spells"].append({"definition": {"name": "Misty Step"}})
    newer["data"]["inventory"].append({"equipped": False, "definition": {"id": 4, "name": "Ring of Protection", "magic": True}})
    diff = changes(old, summarize(newer))
    assert "Level 3 → 4" in diff and any("Misty Step" in d for d in diff) and any("Ring of Protection" in d for d in diff)
    assert changes(None, old) == [] and changes(old, copy.deepcopy(old)) == []


def test_snapshots_are_dated_and_not_duplicated(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "D&D", "")
    first = summarize(character())
    assert db.save_character_snapshot(cid, "123", "https://www.dndbeyond.com/characters/123", first)
    assert not db.save_character_snapshot(cid, "123", "https://www.dndbeyond.com/characters/123", copy.deepcopy(first))
    changed = dict(first, level=4)
    assert db.save_character_snapshot(cid, "123", "https://www.dndbeyond.com/characters/123", changed)
    snaps = db.character_snapshots(cid, "123")
    assert [s["summary"]["level"] for s in snaps] == [4, 3] and snaps[1]["last_checked"] >= snaps[1]["fetched_at"]
    assert db.character_snapshots(cid, "999") == []
    db.close()


def test_item_modifiers_only_when_equipped_and_set_ac_is_a_floor():
    data = character()["data"]
    data["inventory"] = [
        {"equipped": False, "definition": {"id": 10, "name": "Hasted", "magic": True}},
        {"equipped": True, "definition": {"id": 11, "name": "Mage Armour", "magic": True}}]
    data["modifiers"]["item"] = [{"type": "bonus", "subType": "armor-class", "value": 2, "componentId": 10},
                                 {"type": "bonus", "subType": "speed", "value": 40, "componentId": 10},
                                 {"type": "set", "subType": "armor-class", "value": 15, "componentId": 11},
                                 {"type": "bonus", "subType": "armor-class", "value": 3, "componentId": 11}]
    s = summarize({"data": data})
    assert s["ac_estimate"] == 16          # 10 + DEX 3 + 3; "at least 15" already beaten; Hasted not equipped
    assert s["speed"] == 30


def test_saves_skills_passives_and_spell_dc():
    data = character()["data"]
    data["classes"] = [{"definition": {"name": "Bard", "spellCastingAbilityId": 6}, "level": 5}]
    data["modifiers"]["class"] = [{"type": "proficiency", "subType": "dexterity-saving-throws"},
                                  {"type": "proficiency", "subType": "perception"},
                                  {"type": "expertise", "subType": "stealth"},
                                  {"type": "half-proficiency", "subType": "ability-checks"},
                                  {"type": "language", "subType": "thieves-cant"},
                                  {"type": "proficiency", "subType": "light-armor"}]
    s = summarize({"data": data})
    assert s["proficiency_bonus"] == 3
    assert s["saves"]["DEX"] == {"bonus": 3 + 3, "proficient": True} and s["saves"]["STR"]["bonus"] == 3
    assert s["skills"]["Stealth"]["bonus"] == 3 + 6 and s["skills"]["Perception"]["bonus"] == 1 + 3
    assert s["skills"]["Arcana"] == {"bonus": 0 + 1, "stat": "INT", "level": "half"}     # Jack of All Trades
    assert s["passive"]["Perception"] == 14
    assert s["spellcasting"] == [{"class": "Bard", "ability": "CHA", "dc": 8 + 3 - 1, "attack": 3 - 1}]
    assert "Light Armor" in s["proficiencies"] and "Thieves Cant" in s["languages"]


def test_changes_include_skills_but_not_fields_old_snapshots_lack():
    new = summarize(character())
    old = {k: v for k, v in new.items() if k not in ("skills", "saves", "proficiency_bonus", "speed", "initiative")}
    assert changes(old, new) == []
    older = copy.deepcopy(new); older["skills"]["Stealth"]["bonus"] -= 2
    assert any(d.startswith("Stealth") for d in changes(older, new))


def test_weapon_attack_and_damage():
    data = character()["data"]
    data["modifiers"]["class"] = [{"type": "proficiency", "subType": "simple-weapons"}]
    data["inventory"] = [{"equipped": True, "definition": {"id": 7, "name": "Keydagger (Dagger, +1)", "type": "Dagger", "categoryId": 1,
                          "attackType": 1, "damage": {"diceString": "1d4"}, "damageType": "Piercing",
                          "properties": [{"name": "Finesse"}, {"name": "Light"}],
                          "grantedModifiers": [{"type": "bonus", "subType": "magic", "value": 1}]}},
                         {"equipped": True, "definition": {"id": 8, "name": "Longsword", "type": "Longsword", "categoryId": 2,
                          "attackType": 1, "damage": {"diceString": "1d8"}, "damageType": "Slashing", "properties": []}}]
    data["actions"] = {"class": [{"name": "Sneak Attack", "dice": {"diceString": "2d6"}}, {"name": "Bardic Inspiration", "dice": {"diceString": "1d6"}}]}
    s = summarize({"data": data})
    w = {x["name"]: x for x in s["weapons"]}
    assert (w["Keydagger (Dagger, +1)"]["attack"], w["Keydagger (Dagger, +1)"]["damage_bonus"]) == (3 + 2 + 1, 3 + 1)   # DEX (finesse) + prof + magic
    assert (w["Longsword"]["attack"], w["Longsword"]["proficient"]) == (3, False)                                      # STR, not proficient
    assert s["extra_damage"] == [{"name": "Sneak Attack", "dice": "2d6"}]
