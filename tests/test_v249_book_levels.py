"""v2.49: book levels per campaign, Game system editions, phrase matching, one word differs, 2014 spells."""
import json

from app.rules_edition import (campaign_edition, book_edition, default_level, level_of, spell_order, is_campaign_book,
                               LEVEL_THRESHOLD)
from app.name_review import NameIndex, find_suggestions
from app.spell_book import parse_spells
from app.book_names import book_terms


def test_game_system_names_for_the_2024_rules():
    for s in ("D&D 5.5e", "D&D 5.5e (2024 rules)", "5.5th Edition", "One D&D", "OneDnD", "D&D 2024"):
        assert campaign_edition(s) == "2024", s
    assert campaign_edition("D&D 5e") == "2014" and campaign_edition("D&D 5e (2014 rules)") == "2014"
    assert campaign_edition("D&D 5e + 5.5e mixed (2024 main)") == "mixed-2024"
    assert campaign_edition("D&D 5e + 5.5e mixed (2014 main)") == "mixed-2014"
    assert campaign_edition("Pathfinder 2e") == "" and campaign_edition("") == ""


def test_default_levels_follow_the_edition_but_not_for_the_adventure():
    camp = "Wild Beyond the Witchlight"
    assert is_campaign_book("The Wild Beyond the Witchlight.md", camp)
    # a 2014 adventure played with 2024 rules is still the Campaign book
    assert default_level("The Wild Beyond the Witchlight.md", "Adventure", "2014 rules (5e)", camp, "2024") == "campaign"
    assert default_level("Player's Handbook (2024).md", "Core Rulebook", "2024 rules (5.5e)", camp, "2024") == "rules"
    assert default_level("Player's Handbook (2014).md", "Core Rulebook", "2014 rules (5e)", camp, "2024") == "other"
    assert default_level("Player's Handbook (2014).md", "Core Rulebook", "2014 rules (5e)", camp, "2014") == "rules"
    assert default_level("Player's Handbook (2014).md", "Core Rulebook", "2014 rules (5e)", camp, "mixed-2024") == "rules"
    assert default_level("Curse of Strahd.md", "Adventure", "2014 rules (5e)", camp, "2024") == "off"
    assert default_level("Sage Advice Compendium (2025).md", "Supplement", "", camp, "2024") == "other"
    assert book_edition("Monster Manual (2025).md") == "2024" and book_edition("x", "Legacy/Noncore") == "2014"


def test_a_level_you_set_wins_and_off_books_give_no_spells():
    rows = [{"source_name": "Player's Handbook (2014).md", "source_category": "Core Rulebook", "use_level": "",
             "metadata_json": json.dumps({"rules": "2014 rules (5e)"})},
            {"source_name": "Player's Handbook (2024).md", "source_category": "Core Rulebook", "use_level": "",
             "metadata_json": json.dumps({"rules": "2024 rules (5.5e)"})},
            {"source_name": "Curse of Strahd.md", "source_category": "Adventure", "use_level": "", "metadata_json": "{}"},
            {"source_name": "Tomb of Annihilation.md", "source_category": "Adventure", "use_level": "rules", "metadata_json": "{}"}]
    assert level_of(rows[3], "W", "2024") == ("rules", True)
    order = [r["source_name"] for r in spell_order(rows, "W", "2024")]
    assert order[0] == "Player's Handbook (2024).md" and "Curse of Strahd.md" not in order
    order14 = [r["source_name"] for r in spell_order(rows, "W", "mixed-2014")]
    assert order14.index("Player's Handbook (2014).md") < order14.index("Player's Handbook (2024).md")


def _find(text, idx):
    found, _ = find_suggestions([{"_edit_id": 1, "start": 0, "speaker_id": "", "text": text}], idx, {"hall", "house", "the", "of", "we"},
                                use_books=True, skip_known=True)
    return [(f["heard"], f["options"][0], f["kind"], f.get("level")) for f in found]


def test_the_campaign_book_wins_and_names_already_right_are_left_alone():
    idx = NameIndex([], book_names=[("Hall of Illusions", "Witchlight.md", "campaign"), ("Illusionist", "Sage.md", "other"),
                                    ("Illusionists", "Heroes.md", "other")])
    assert _find("We go to the hall of Illusions now.", idx) == []          # right already: "Illusions" is not "corrected"
    assert _find("Illusions everywhere.", idx) == []                         # 90% < Other's 92%
    assert _find("The House of Illusions is here.", idx) == [("House of Illusions", "Hall of Illusions", "possible", "campaign")]
    assert _find("The Hall of Illusion.", idx)[0][:2] == ("Hall of Illusion", "Hall of Illusions")   # 97% close (v2.50: as a book name)


def test_levels_decide_before_closeness():
    idx = NameIndex([], book_names=[("Zarovich", "Ravenloft.md", "other"), ("Zarovick", "Adventure.md", "campaign")])
    got = _find("Then Zarovic arrived.", idx)
    assert got and got[0][1] == "Zarovick" and got[0][3] == "campaign"   # the campaign book wins even if the other is as close
    off = NameIndex([], book_names=[("Zarovich", "Ravenloft.md", "off")])
    assert _find("Then Zarovic arrived.", off) == []


def test_2014_spells_have_dice_and_are_names():
    text = ("# Spells\n\n#### Fire Bolt\n*Evocation cantrip*\n___\nYou hurl a mote of fire. The target takes 1d10 fire damage. "
            "This spell's damage increases by 1d10 when you reach 5th level (2d10), 11th level (3d10), and 17th level (4d10).\n\n"
            "#### Fireball\n*3rd-level evocation*\n___\nEach creature takes 8d6 fire damage on a failed save. When you cast this "
            "spell using a spell slot of 4th level or higher, the damage increases by 1d6 for each slot level above 3rd.\n\n"
            "#### Minor Illusion\n*Illusion cantrip*\n___\nYou create a sound. You can cast minor illusion again.\n")
    p = parse_spells(text)
    assert p["fireball"]["dice"] == (8, 6) and p["fireball"]["level"] == 3 and p["fireball"]["type"] == "Fire"
    assert p["fire bolt"]["cantrip_steps"] == (2, 3, 4) and p["fireball"]["higher"] == (1, 6)
    names = {t["term"] for t in book_terms(text) if t["name_like"]}
    assert {"Minor Illusion", "Fireball", "Fire Bolt"} <= names
    assert LEVEL_THRESHOLD["campaign"] < LEVEL_THRESHOLD["rules"] < LEVEL_THRESHOLD["other"]


def test_book_levels_stored_per_campaign(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("Wild Beyond the Witchlight", "D&D 5.5e", "")
    sid = db.save_reference_source(cid, {"path": "C:/b/PHB14.md", "name": "Player's Handbook (2014).md", "category": "Core Rulebook",
                                         "content": "x", "hash": "h"}, ["Minor Illusion"], ["Minor Illusion"])
    assert db.book_levels(cid)[sid] == ("other", False)
    assert db.book_names(cid) == [("Minor Illusion", "Player's Handbook (2014).md", "other")]
    db.set_reference_level(sid, "off")
    assert db.book_levels(cid)[sid] == ("off", True) and db.book_names(cid) == []
    db.update_campaign(cid, "Wild Beyond the Witchlight", "D&D 5e", "")
    db.set_reference_level(sid, "")
    assert db.book_levels(cid)[sid] == ("rules", False)   # follows the Game system
