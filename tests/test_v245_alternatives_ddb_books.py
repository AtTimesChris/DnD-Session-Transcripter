"""v2.45: Alternatives (versions with the same words shown once) and D&D Beyond book details from its public
catalogue (matching a file name to the right book and edition, the category guess, storing the details)."""
from app.range_transcribe import distinct_versions, normalised, ALTERNATIVES
from app.reference_library import parse_ddb_catalogue, match_ddb_source, ddb_category_guess
from app.book_manager import ddb_summary

CONFIG = {"sourceCategories": [{"id": 26, "name": "5e Core Rules"}, {"id": 24, "name": "5.5e Core Rules"},
                               {"id": 1, "name": "5e Expanded Rules"}, {"id": 38, "name": "5.5e Expanded Rules"},
                               {"id": 21, "name": "Kobold Press"}],
          "sources": [
              {"id": 2, "name": "PHB", "description": "Player’s Handbook (2014)", "sourceCategoryId": 26, "isReleased": True, "sourceURL": "sources/dnd/phb-2014"},
              {"id": 145, "name": "PHB-2024", "description": "Player’s Handbook", "sourceCategoryId": 24, "isReleased": True, "sourceURL": "sources/dnd/phb-2024"},
              {"id": 5, "name": "MM", "description": "Monster Manual (2014)", "sourceCategoryId": 26, "isReleased": True, "sourceURL": "sources/dnd/mm-2014"},
              {"id": 147, "name": "MM-2024", "description": "Monster Manual", "sourceCategoryId": 24, "isReleased": True, "sourceURL": "sources/dnd/mm-2024"},
              {"id": 79, "name": "TWBtW", "description": "The Wild Beyond the Witchlight", "sourceCategoryId": 1, "isReleased": True, "sourceURL": "sources/dnd/twbtw"},
              {"id": 205, "name": "FRHoF", "description": "Forgotten Realms: Heroes of Faerûn", "sourceCategoryId": 38, "isReleased": True, "sourceURL": "sources/dnd/frhof"},
              {"id": 206, "name": "FRAiF", "description": "Forgotten Realms: Adventures in Faerûn", "sourceCategoryId": 38, "isReleased": True, "sourceURL": "sources/dnd/fraif"},
              {"id": 238, "name": "NWB", "description": "Northlands Worldbook", "sourceCategoryId": 21, "isReleased": True, "sourceURL": "sources/dnd/nwb"},
              {"id": 999, "name": "X", "description": "Unreleased Thing", "sourceCategoryId": 38, "isReleased": False, "sourceURL": "sources/dnd/x"}]}


def best(title):
    m = match_ddb_source(title, parse_ddb_catalogue(CONFIG))
    return m[0][1]["abbr"] if m else None


def test_file_names_match_the_right_book_and_edition():
    assert best("Player's Handbook (2024)") == "PHB-2024"
    assert best("Player's Handbook (2014)") == "PHB"
    assert best("Monster Manual (2025)") == "MM-2024"
    assert best("The Wild Beyond the Witchlight") == "TWBtW"
    assert best("Forgotten Realms_ Heroes of Faerûn") == "FRHoF"
    assert best("Forgotten Realms_ Adventures in Faerûn") == "FRAiF"
    assert best("Unreleased Thing") is None
    assert best("ChatGPT-D&D Local Session Keeper notes") is None


def test_catalogue_groups_and_category_guess():
    cat = {s["abbr"]: s for s in parse_ddb_catalogue(CONFIG)}
    assert cat["NWB"]["group"] == "Kobold Press" and cat["TWBtW"]["url"] == "https://www.dndbeyond.com/sources/dnd/twbtw"
    assert ddb_category_guess("Player’s Handbook") == "Core Rulebook"
    assert ddb_category_guess("Monster Manual") == "Bestiary / Monster Book"
    assert ddb_category_guess("Forgotten Realms: Adventures in Faerûn", "The world of Faerûn is a setting for every kind of fantasy adventure") == "Campaign Setting"
    assert ddb_category_guess("The Wild Beyond the Witchlight", "A wickedly whimsical adventure for the world’s greatest roleplaying game.") == "Adventure"


def test_versions_with_the_same_words_are_shown_once():
    vs = [{"label": "A", "segments": [{"text": "Now, double 920."}]},
          {"label": "B", "segments": [{"text": "now double 920"}]},
          {"label": "C", "segments": [{"text": "Good girl! Double not twice!"}]}]
    out = distinct_versions(vs)
    assert "same_as" not in out[0] and out[1]["same_as"] == "A" and "same_as" not in out[2]
    assert normalised("Chromatic Orb!") == "chromatic orb"
    assert len(ALTERNATIVES) == 4 and ALTERNATIVES[0]["beam_size"] == 10   # v2.46: D · short pieces


def test_book_details_stored_and_shown(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("W", "D&D", "")
    sid = db.save_reference_source(cid, {"path": "C:/b/PHB.md", "name": "Player's Handbook (2024).md", "category": "Other / Unclassified",
                                         "content": "x", "hash": "h"}, [], [])
    meta = {"provider": "D&D Beyond", "title": "Player’s Handbook", "abbreviation": "PHB-2024", "rules": "2024 rules (5.5e)",
            "published_date": "2024-09-17"}
    db.set_reference_metadata(sid, meta, "Core Rulebook")
    (s,) = db.reference_source_list(cid)
    assert s["source_category"] == "Core Rulebook"
    assert ddb_summary(s["metadata_json"]) == "PHB-2024 · 2024 rules (5.5e) · 2024-09-17"
    assert ddb_summary('{"provider": "Google Books"}') == ""
    db.close()
