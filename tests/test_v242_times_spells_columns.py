import os
from app.markup_split import aligned_cuts, split_by_parts
from app.spell_book import parse_spells, spells_from_books, expected_dice, dice_text
from app.roll_finder import sheet, assess
from app import column_order

WORDS = [(" Oh,", 1347.8), (" do", 1347.9), (" they?", 1347.9), (" Okay.", 1348.2), (" Oh", 1348.5), (" my", 1348.8), (" word,", 1348.9),
         (" then.", 1349.2), (" Yay!", 1349.5), (" Here", 1351.6), (" we", 1352.0), (" go.", 1353.2), (" Time", 1353.5), (" for", 1353.7),
         (" some", 1353.9), (" weak", 1354.5), (" damage.", 1355.1), (" So", 1356.3), (" it's", 1356.7),
         (" 88.", 1357.0), (" 88?", 1359.5), (" Wow,", 1360.3), (" you", 1360.8), (" got", 1360.9), (" a", 1361.0),
         (" level", 1361.1), (" 2.", 1361.3), (" Level", 1361.5), (" 2.", 1361.8)]
WORDS = [{"word": w, "start": s, "end": s + 0.2} for w, s in WORDS]
TEXTS = ["Okay, oh my word!", "Yay!", "Here we go. Time for some weak damage. So it's 8d8.",
         "8d8? Wow, did you cast it at level 2?", "Level 2."]


def test_split_times_follow_whisper_words_after_editing():
    assert aligned_cuts(TEXTS, WORDS, 1347.8, 1362.0) == [1349.5, 1351.6, 1359.5, 1361.5]
    parts = split_by_parts({"_edit_id": "x", "start": 1347.8, "end": 1362.0, "text": "", "speaker_id": "S0"}, TEXTS, words=WORDS)
    assert [(p["start"], p["end"]) for p in parts] == [(1347.8, 1349.5), (1349.5, 1351.6), (1351.6, 1359.5), (1359.5, 1361.5), (1361.5, 1362.0)]
    assert [p["text"] for p in parts] == TEXTS
    # nothing matches: falls back to the share of characters
    parts = split_by_parts({"_edit_id": "x", "start": 0.0, "end": 10.0, "text": ""}, ["aaaa", "bbbb"], words=WORDS)
    assert parts[0]["end"] == parts[1]["start"] and 0 < parts[0]["end"] < 10


BOOK = """
#### Chromatic Orb
*Level 1 Evocation*
___
- **Casting Time:** Action
---
You hurl an orb of energy at a target within range. Make a ranged spell attack. On a hit, the target takes 3d8 damage of the type you chose.
***Using a Higher-Level Spell Slot.*** The damage increases by 1d8 for each spell slot level above 1.

**Classes:** Sorcerer, Wizard

#### Fire Bolt
*Evocation Cantrip*
___
On a hit, the target takes 1d10 Fire damage.
***Cantrip Upgrade.*** The damage increases by 1d10 when you reach levels 5 (2d10), 11 (3d10), and 17 (4d10).

#### Mage Armor
*Level 1 Abjuration*
___
The target's base AC becomes 13 plus its Dexterity modifier.
"""


def test_spell_reader():
    sp = parse_spells(BOOK)
    assert sp["chromatic orb"]["level"] == 1 and sp["chromatic orb"]["higher"] == (1, 8)
    assert sp["fire bolt"]["level"] == 0 and sp["fire bolt"]["dice"] == (1, 10) and sp["fire bolt"]["cantrip_steps"] == (2, 3, 4)
    assert sp["mage armor"]["dice"] is None
    assert spells_from_books(["no spells here", BOOK])["chromatic orb"]["name"] == "Chromatic Orb"
    orb = sp["chromatic orb"]
    assert dice_text(expected_dice(orb, 2)) == "4d8" and dice_text(expected_dice(orb, 2, critical=True)) == "8d8"
    assert dice_text(expected_dice(sp["fire bolt"], character_level=6)) == "2d10"


def test_spell_damage_checked_against_the_book():
    summary = {"spells": ["Chromatic Orb"], "level": 5, "weapons": [], "extra_damage": []}
    spells = parse_spells(BOOK)
    wide = "and shoot your chromatic award. Nat 20! So it's 8d8. you cast at level 2? Level 2."
    r = {"kind": "damage", "dice": [(8, 8)], "bonus": None, "total": None}
    info = sheet(summary, ("damage", None), "Nat 20! So it's 8d8. you cast at level 2?", r, wide=wide, spells=spells)
    assert info["label"] == "spell damage (Chromatic Orb at level 2: 8d8, critical)"
    assert assess(r, info).endswith(": fits")
    # no critical said: 8d8 is the level 2 dice doubled
    info = sheet(summary, ("damage", None), "So it's 8d8. you cast at level 2?", r, wide=wide.replace("Nat 20! ", ""), spells=spells)
    assert "a critical hit?" in assess(r, info)
    r4 = {"kind": "damage", "dice": [(3, 8)], "bonus": None, "total": None}
    assert assess(r4, info).startswith("said 3d8")
    t = {"kind": "damage", "dice": [], "bonus": None, "total": 40}
    assert "outside 4d8" in assess(t, sheet(summary, ("damage", None), "you cast at level 2?", t, wide=wide.replace("Nat 20! ", ""), spells=spells))


def test_column_order_kept(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QTableWidget
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(column_order, "_path", lambda: tmp_path / "ui_layout.json")
    t = QTableWidget(0, 6); h = t.horizontalHeader()
    column_order.arrange(h, "editor", [0, 1, 3, 2, 4, 5])
    assert [h.logicalIndex(v) for v in range(6)] == [0, 1, 3, 2, 4, 5]
    h.moveSection(h.visualIndex(5), 0)          # the user drags a column
    t2 = QTableWidget(0, 6); h2 = t2.horizontalHeader()
    column_order.arrange(h2, "editor", [0, 1, 3, 2, 4, 5])
    assert [h2.logicalIndex(v) for v in range(6)] == [5, 0, 1, 3, 2, 4]
    t3 = QTableWidget(0, 7)                      # a column added later: the saved order no longer fits, default used
    assert column_order.arrange(t3.horizontalHeader(), "editor", list(range(7))) == list(range(7))
