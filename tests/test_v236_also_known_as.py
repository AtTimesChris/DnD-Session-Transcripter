from app.name_review import NameIndex, find_suggestions

ROWS = [{"canonical_name": "Endelyn Moongrave", "aliases": "Endelin Moongrave", "also_known_as": "Creeping Lyn"},
        {"canonical_name": "Biscuit", "aliases": "Bisquit", "also_known_as": ""}]


def suggest(text, rows=ROWS):
    segs = [{"_edit_id": "a", "start": 0, "speaker_id": "S", "text": text, "speaker_confirmed": False}]
    out, _ = find_suggestions(segs, NameIndex(rows), set())
    return [(s["heard"], s["options"][0]) for s in out]


def test_also_known_as_is_never_corrected_to_the_main_name():
    assert suggest("Creeping Lyn walks in.") == []


def test_misspelt_also_known_as_is_fixed_to_itself():
    # its words are targets of their own (words of 4+ letters, as for every name)
    assert ("Creepping", "Creeping") in suggest("Creepping Lyn walks in.")


def test_mistranscriptions_still_become_the_canonical_name():
    assert ("Bisquit", "Biscuit") in suggest("Bisquit barks.")
    assert ("Endelin Moongrave", "Endelyn Moongrave") in suggest("Endelin Moongrave smiles.")


def test_database_keeps_also_known_as_and_sends_it_to_whisper(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "D&D", "")
    db.save_campaign_dictionary(cid, [{"canonical_name": "Endelyn Moongrave", "also_known_as": "Creeping Lyn",
                                       "aliases": "Endelin Moongrave", "approved_for_whisper": True}])
    e = db.campaign_dictionary_entries(cid)[0]
    assert e["also_known_as"] == "Creeping Lyn" and e["aliases"] == "Endelin Moongrave"
    names, _notes, _terms = db._vocabulary_groups(cid)
    assert "Creeping Lyn" in names and "Endelin Moongrave" not in names
    db.close()


def test_old_database_gets_the_column_without_losing_aliases(tmp_path):
    import sqlite3
    from app.database import Database
    path = str(tmp_path / "old.sqlite")
    db = Database(path); cid = db.create_campaign("W", "D&D", "")
    db.save_campaign_dictionary(cid, [{"canonical_name": "Biscuit", "aliases": "Bisquit"}]); db.close()
    con = sqlite3.connect(path)   # make it look like a pre-v2.36 database
    con.execute("ALTER TABLE campaign_dictionary DROP COLUMN also_known_as"); con.commit(); con.close()
    db = Database(path)
    e = db.campaign_dictionary_entries(cid)[0]
    assert e["aliases"] == "Bisquit" and e["also_known_as"] == ""
    db.close()


def test_wrong_spelling_of_an_also_known_as_goes_to_that_name():
    rows = [{"canonical_name": "Endelyn Moongrave", "also_known_as": "Creeping Lyn",
             "aliases": "Endelin Moongrave, Creeping Lynn, Creeping Lin"}]
    got = suggest("Creeping Lynn and Endelin Moongrave.", rows)
    assert ("Creeping Lynn", "Creeping Lyn") in got and ("Endelin Moongrave", "Endelyn Moongrave") in got
