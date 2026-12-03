"""v2.43: DM attack phrases, rows nobody asked for, double nat 20s, whole spell names in Correct names, the order
of names sent to Whisper, and the D&D books window's checks."""
from app.roll_finder import dm_attack_check, find_rolls, session_stats, read_results
from app.name_review import NameIndex, find_suggestions
from app.book_manager import book_status, _hash_text


def seg(i, t, text, sid="SPEAKER_01"):
    return {"_edit_id": i, "start": float(t), "end": float(t) + 2, "text": text, "speaker_id": sid}


def test_more_dm_attack_phrases():
    dm = {"SPEAKER_00"}
    for text in ("And stabs at you.", "So, we'll take a swing at you.", "And he's going to come in for a swing.",
                 "The mimic's going to attack you.", "What is your AC?", "the giant fist that comes down to smash you"):
        assert dm_attack_check(text, "SPEAKER_00", dm) == ("dm_attack", None), text
    assert dm_attack_check("Okay, roll for attack.", "SPEAKER_00", dm) is None   # asking a player to attack


def test_dm_attack_inside_another_roll_starts_its_own_row():
    rows = [seg(1, 0, "Roll damage.", "SPEAKER_00"), seg(2, 3, "What is your AC?", "SPEAKER_00"), seg(3, 5, "16.")]
    events = find_rolls(rows, dm={"SPEAKER_00"})
    assert [e["check"][0] for e in events] == ["damage", "dm_attack"]


def test_rows_nobody_asked_for_are_marked():
    rows = [seg(1, 0, "Twenty-three points of damage.", "SPEAKER_01"), seg(2, 200, "Roll me a dexterity check.", "SPEAKER_00"),
            seg(3, 400, "Wow, Double Nat 20.", "SPEAKER_04")]
    events = find_rolls(rows, dm={"SPEAKER_00"})
    assert [bool(e["unasked"]) for e in events] == [True, False, True]


def test_double_nat_20_counts_both_dice():
    r = [x for x in read_results("Wow, Double Nat 20.") if x.get("nat")][0]
    assert r["nat"] == 20 and r["nat_dice"] == 2
    assert [x for x in read_results("That's a nat 20.") if x.get("nat")][0]["nat_dice"] == 1
    stats = session_stats([{"kind": "roll", "character": "Velmaris", "nat": 20, "nat_dice": 2, "check_kind": "attack"}])
    assert stats["Velmaris"]["nat20"] == 2 and stats["Velmaris"]["rolls"] == 1


def _index():
    rows = [{"canonical_name": "Vicious Mockery", "category": "Spell"}, {"canonical_name": "Thunderwave", "category": "Spell"},
            {"canonical_name": "Chromatic Orb", "category": "Spell"}, {"canonical_name": "Agdon Longscarf", "category": "NPC"},
            {"canonical_name": "Biscuit", "category": "NPC"}]
    return NameIndex(rows)


def _found(text):
    sug, _ = find_suggestions([{"_edit_id": 1, "start": 0, "text": text}], _index(), set())
    return [(s["heard"], s["options"]) for s in sug]


def test_spell_words_are_not_matched_alone():
    assert _found("<Mickey>'s here!") == []                      # was offered as Mockery
    assert _found("Whats Agden doing then?") == [("Agden", ["Agdon", "Agdon Longscarf"])]   # NPC words still work


def test_pair_preferred_to_one_word():
    assert _found("I'm going to cast Thunder Wave.") == [("Thunder Wave", ["Thunderwave"])]


def test_whole_spell_name_misheard_and_plural_left_alone():
    assert _found("I cast Vicous Mockery on him.") == [("Vicous Mockery", ["Vicious Mockery"])]
    assert _found("You know my chromatic orbs,") == []


def test_names_sent_to_whisper_most_used_last(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("W", "D&D", "")
    names = [{"canonical_name": n, "category": c, "approved_for_whisper": True} for n, c in
             [("Bryony", "Character")] + [(f"Zzname{i:03d} Longword", "NPC") for i in range(60)] + [("Agdon Longscarf", "NPC")]]
    db.save_campaign_dictionary(cid, names)
    prompt = db.campaign_prompt_context(cid)
    assert prompt.rstrip().endswith("Bryony")       # a character is last, so it is never cut off
    db.close()


def test_book_status_flags(tmp_path):
    new_dir, old_dir = tmp_path / "DnD Books", tmp_path / "old"
    new_dir.mkdir(); old_dir.mkdir()
    (old_dir / "PHB.md").write_text("old text", encoding="utf-8")
    (new_dir / "PHB.md").write_text("fixed text", encoding="utf-8")
    import os, time
    os.utime(old_dir / "PHB.md", (time.time() - 1000, time.time() - 1000))
    sources = [{"id": "a", "source_path": str(new_dir / "PHB.md"), "source_name": "PHB.md", "content_hash": _hash_text("old text")},
               {"id": "b", "source_path": str(old_dir / "PHB.md"), "source_name": "PHB.md", "content_hash": _hash_text("old text")},
               {"id": "c", "source_path": str(old_dir / "Gone.md"), "source_name": "Gone.md", "content_hash": _hash_text("x")}]
    st = book_status(sources)
    assert any("changed since it was imported" in p for p in st["a"]) and any("same text as row 2" in p for p in st["a"])
    assert any("a newer file with this name" in p for p in st["b"])
    assert st["c"] == ["file not found"]


def test_book_relink_category_and_remove(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("W", "D&D", "")
    sid = db.save_reference_source(cid, {"path": "C:/old/PHB.md", "name": "PHB.md", "category": "Core Rulebook",
                                         "content": "old", "hash": _hash_text("old")}, ["Thunderwave", "Fireball"], ["Thunderwave"])
    db.relink_reference_source(sid, "C:/new/PHB.md", "PHB.md", "new text", _hash_text("new text"))
    db.set_reference_category(sid, "Player Option / Character Options")
    (s,) = db.reference_source_list(cid)
    assert s["source_path"] == "C:/new/PHB.md" and s["source_category"].startswith("Player") and (s["terms"], s["approved"]) == (2, 1)
    assert db.reference_content(sid) == "new text"
    db.replace_reference_terms(sid, ["Fireball"], ["Fireball"])
    assert db.reference_source_list(cid)[0]["approved"] == 1
    db.delete_reference_source(sid)
    assert db.reference_source_list(cid) == [] and db.conn.execute("SELECT COUNT(*) FROM reference_terms").fetchone()[0] == 0
    db.close()
