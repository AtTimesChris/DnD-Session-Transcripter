import json

import pytest

from app.ddb_spells_items import (combine, clean_name, parse_character, parse_pdf_fields, load_character_file, whisper_default,
                                  SPELL, ITEM, FEAT, GEAR)

# Shaped like D&D Beyond's character data (trimmed), with the kinds of homebrew names seen in the campaign.
PAYLOAD = {"data": {
    "name": "Pip Thistle",
    "spells": {"class": [{"definition": {"name": "Mage Hand"}}], "item": [{"definition": {"name": "Haste"}}],
               "race": [], "feat": None},
    "classSpells": [{"spells": [{"definition": {"name": "Booming Blade"}}, {"definition": {"name": "Shield"}}]}],
    "inventory": [{"definition": {"name": "COPY_OF_Misty Step - Known Spell - \U0001F47B (5.5e)", "magic": True}},
                  {"definition": {"name": "Pip - Known Spell - \U0001F9D9", "magic": True}},
                  {"definition": {"name": "Hasted - \U0001F47B\U0001F9C2 (40ft speed)", "magic": True}},
                  {"definition": {"name": "Ring of Water Walking", "magic": True}},
                  {"definition": {"name": "Keydagger (Dagger, +1)", "magic": True}},
                  {"definition": {"name": "Rope", "magic": False}},
                  {"definition": {"name": "Dagger", "magic": False}}],
    "customItems": [{"name": "WAND OF WHIMSY"}, {"name": "Lost: Star Compass"}, {"name": "Boon - Frighten Advantage"}],
    "feats": [{"definition": {"name": "Dark Bargain"}}, {"definition": {"name": "Flaming Fist Mercenary Ability Score Increase"}}],
}}


def test_clean_name():
    assert clean_name("COPY_OF_Misty Step - Known Spell - \U0001F47B (5.5e)") == "Misty Step"
    assert clean_name("Agden Longscarfs' Scarf \U0001F9D9‍♀️ (10ft Bonus speed)") == "Agden Longscarfs' Scarf"
    assert clean_name("WAND OF WHIMSY") == "Wand of Whimsy"
    assert clean_name("Lost: Star Compass") == "Star Compass"
    assert clean_name("\U0001F47B\U0001F9C2") == ""


def test_parse_character_categories_and_defaults():
    who, rows = parse_character(PAYLOAD)
    got = {r["name"]: (r["category"], r["default"]) for r in rows}
    assert who == "Pip Thistle"
    assert got["Misty Step"] == (SPELL, True) and got["Haste"] == (SPELL, True) and got["Booming Blade"] == (SPELL, True)
    assert got["Ring of Water Walking"] == (ITEM, True) and got["Keydagger"] == (ITEM, True)
    assert got["Wand of Whimsy"] == (ITEM, True) and got["Star Compass"] == (ITEM, True)
    assert got["Hasted"] == (ITEM, False)            # an effect tracker, not a real item name
    assert got["Rope"] == (GEAR, False) and got["Dark Bargain"] == (FEAT, True)
    assert "Pip" not in got                          # the character's own "known spell" tracker
    assert not any("Ability Score" in n or n.startswith("Boon") for n in got)


def test_whisper_default_only_for_longer_names():
    assert whisper_default("Booming Blade") and not whisper_default("Shield")


def test_pdf_fields_best_effort():
    who, rows = parse_pdf_fields({"CharacterName": "Pip", "spellName0": "Shield", "spellName1": "Misty Step",
                                  "Eq Name0": "2 Daggers", "Eq Name1": "Cloak of Elvenkind", "AC": "15"})
    got = {r["name"]: r["category"] for r in rows}
    assert who == "Pip" and got == {"Misty Step": SPELL, "Shield": SPELL, "Cloak of Elvenkind": ITEM, "Daggers": ITEM}


def test_load_json_file_and_reject_other_json(tmp_path):
    good = tmp_path / "pip.json"; good.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    who, rows, how = load_character_file(good)
    assert who == "Pip Thistle" and rows and how == "character data file"
    bad = tmp_path / "other.json"; bad.write_text(json.dumps({"hello": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_character_file(bad)


def test_combine_lists_every_character_once_per_name():
    rows = combine([{"name": "Haste", "category": SPELL, "raw": "Haste", "default": True, "who": "Pip"},
                    {"name": "haste", "category": SPELL, "raw": "haste", "default": True, "who": "Bruk"},
                    {"name": "Rope", "category": GEAR, "raw": "Rope", "default": False, "who": "Pip"}])
    assert [(r["name"], r["who"]) for r in rows] == [("Haste", "Pip, Bruk"), ("Rope", "Pip")]
