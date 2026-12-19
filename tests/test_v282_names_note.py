"""v2.82 (N172): the People and places note: each name with the sessions it is said in; your own writing kept."""
import logging

from app.name_index import mentions, names_markdown, write_names_note


def _e(name, cat="NPC", also=""):
    return {"canonical_name": name, "category": cat, "also_known_as": also}


ENTRIES = [_e("Zorbo"), _e("Mistvale", "Location", "the Vale"), _e("Fire Bolt", "Spell"), _e("Old Pim", also="Pim")]
SESSIONS = [("Session 1", [{"text": "Zorbo waves. zorbo's hat!"}, {"text": "We reach the Vale."}]),
            ("Session 2", [{"text": "Pim again, Old Pim and Zorbo."}, {"text": "Zorbonia is not him. Fire Bolt!"}])]


def test_names_are_counted_per_session_whole_words_only():
    found = mentions(ENTRIES, SESSIONS)
    assert found == {"Zorbo": [("Session 1", 2), ("Session 2", 1)], "Mistvale": [("Session 1", 1)], "Old Pim": [("Session 2", 2)]}
    # "zorbo's" counts; "Zorbonia" does not
    assert "Fire Bolt" not in found   # spells are left out


def test_markdown_lists_each_kind():
    text = names_markdown(ENTRIES, mentions(ENTRIES, SESSIONS), lambda t: f"[[{t}]]")
    assert "### NPC" in text and "### Location" in text and "Spell" not in text
    assert "- **Old Pim** (also Pim): [[Session 2]] (2)" in text
    assert "- **Mistvale** (also the Vale): [[Session 1]] (1)" in text
    assert names_markdown([], {}, str).startswith("_No people")


def test_your_writing_stays(tmp_path):
    p = tmp_path / "People and places.md"
    assert write_names_note(p, "Probe", "one") == "created"
    p.write_text(p.read_text(encoding="utf-8").replace("## My notes\n", "## My notes\nMine.\n"), encoding="utf-8")
    assert write_names_note(p, "Probe", "two") == "updated"
    text = p.read_text(encoding="utf-8")
    assert "two" in text and "one" not in text and "Mine." in text
    p.write_text("All mine now.", encoding="utf-8")
    assert write_names_note(p, "Probe", "three") == "kept" and p.read_text(encoding="utf-8") == "All mine now."


def test_export_writes_it(tmp_path):
    from app.obsidian import export_names_note
    items = [{"recording_name": "s1.wav", "title": "Night: one", "segments": [{"text": "Zorbo!"}]}]
    path, status = export_names_note({"name": "Probe"}, ENTRIES, items, str(tmp_path), "SK", logging.getLogger("probe"))
    from app.obsidian import safe_folder_name
    assert status == "created" and f"[[{safe_folder_name('Night: one')}|Night: one]] (1)" in path.read_text(encoding="utf-8")


def test_kept_points_are_listed_under_the_name():
    from app.name_index import points_by_name
    entries = [{"canonical_name": "Old Marrow", "category": "NPC", "also_known_as": ""}]
    point = lambda start, text, state="kept": {"start": start, "who": "Lyra", "text": text, "state": state}
    told = points_by_name(entries, [("One", [point(65, "Lyra meets Old Marrow."), point(70, "Old Marrow waves.", "suggested"), point(80, "Lyra sings.")])])
    assert told == {"Old Marrow": [("One", 65, "Lyra meets Old Marrow.")]}
    assert "    - [[One]] 0:01:05: Lyra meets Old Marrow." in names_markdown(entries, {}, lambda t: f"[[{t}]]", told)
