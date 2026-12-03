"""v2.46: book names, Correct names with book names and known words, Combine, books folder, roll finder fixes."""
import os

from app.book_names import book_terms, case_counts, name_like_terms
from app.name_review import NameIndex, find_suggestions, lowercase_vocabulary
from app.book_manager import combine_parts, part_title, folder_status, book_status, combined_path
from app.roll_finder import (read_results, counting, find_rolls, detect_outcome, contributions, notable_moments,
                             session_stats, DM_ROW)
from app.range_transcribe import piece_windows, join_pieces, distinct_versions
from app.alternatives_dialog import changed_words

BOOK = """# Monsters

## Aboleth

The aboleth lurks below. An Aboleth is old. About the aboleth: it is wise.
Has the party met the Aboleth? Waterdeep is a city. They travel to Waterdeep often.
**Talk.** You can talk to the guards in Waterdeep.
You cast Chromatic Orb at the target. Chromatic Orb deals damage. She casts Chromatic Orb again.
Prying Eyes
Everyone in the room looks up.
"""


def test_names_are_words_the_book_capitalises_mid_sentence():
    terms = {t["term"]: t["name_like"] for t in book_terms(BOOK)}
    assert terms["Waterdeep"] is True
    assert terms["Chromatic Orb"] is True
    assert terms.get("About") is False and terms.get("Has") is False   # only capitalised at a sentence start
    assert terms.get("Talk") is False                                   # a bold paragraph label
    assert "Prying Eyes Everyone" not in terms                           # a heading never joins the next line
    lower, capital = case_counts(BOOK)
    assert capital["waterdeep"] >= 2 and "about" not in capital


def test_the_whole_book_is_read_not_the_first_1500_terms():
    import itertools
    made = ["Z" + "".join(p) for p in itertools.islice(itertools.product("abcdefghij", repeat=4), 3000)]
    text = "\n".join(f"They met {n} in the hall." for n in made)
    names = name_like_terms(text)
    assert made[-1] in names and len(names) == 3000


def _seg(text, i=1, start=10.0, reviewed=False):
    return {"_edit_id": i, "start": start, "speaker_id": "S1", "text": text, "speaker_confirmed": reviewed}


def test_book_names_are_offered_only_when_no_campaign_name_fits_and_more_strictly():
    rows = [{"canonical_name": "Agden", "aliases": "", "also_known_as": "", "category": "NPC"}]
    idx = NameIndex(rows, book_names=[("Strahd", "Curse of Strahd.md"), ("Aboleth", "MM.md")])
    lower = lowercase_vocabulary(["the a and it was"])
    found, _ = find_suggestions([_seg("Then Strahdd came, and Agdon too.")], idx, lower, use_books=True)
    got = {f["heard"]: (f["options"][0], f["kind"]) for f in found}
    assert got["Strahdd"] == ("Strahd", "book") and got["Agdon"] == ("Agden", "near")
    off, _ = find_suggestions([_seg("Then Strahdd came.")], idx, lower, use_books=False)
    assert not off
    far, _ = find_suggestions([_seg("Then Strand came.")], idx, lower, use_books=True)   # 0.83 < 0.85
    assert not far


def test_words_already_a_name_are_hidden_when_asked():
    rows = [{"canonical_name": "Granny Nightshade", "aliases": "", "also_known_as": "", "category": "NPC"}]
    idx = NameIndex(rows, known_words={"grannie"})   # a word you chose before (or a name in your notes)
    lower = set()
    shown, _ = find_suggestions([_seg("Then Grannie came.")], idx, lower, threshold=0.6, skip_known=False)
    hidden, _ = find_suggestions([_seg("Then Grannie came.")], idx, lower, threshold=0.6, skip_known=True)
    assert shown and shown[0]["options"][0] == "Granny" and not hidden


def test_combine_puts_each_part_in_its_place_without_its_credits():
    main = "# Welcome\n\nIntro.\n\n------\n\n# Campus Kerfuffle\n\nSee the *Campus Kerfuffle* adventure.\n\n# Hunt for Mage Tower\n\n" \
           "See the *Hunt for Mage Tower* adventure.\n\n# The Magister's Masquerade\n\nSee the *The Magister's Masquerade* adventure.\n\n# Friends\n\nNPCs.\n"
    hunt = "# Hunt for Mage Tower\n\nMascots everywhere.\n\n# Credits\n\nLots of people.\n"
    masq = "# The Magister's Masquerade\n\nDancing.\n\n# Credits\n\nPeople.\n"
    extra = "# Bonus\n\nMore.\n"
    text, placed, appended, left = combine_parts(main, [("A Reckoning", extra), (part_title("Strixhaven_ Hunt for Mage Tower.md", hunt), hunt),
                                                        ("The Magister's Masquerade", masq)])
    assert placed == ["Hunt for Mage Tower", "The Magister's Masquerade"] and appended == ["A Reckoning"]
    assert left == ["Campus Kerfuffle"]
    assert text.index("Mascots everywhere") < text.index("Dancing") < text.index("# Friends") < text.index("More.")
    assert "Lots of people" not in text and "See the *Hunt" not in text


def test_combined_file_never_overwrites(tmp_path):
    main = tmp_path / "Strixhaven_ A Curriculum of Chaos.md"; main.write_text("x")
    first = combined_path(main); assert first.name == "Strixhaven_ A Curriculum of Chaos (combined).md"
    first.write_text("y")
    assert combined_path(main).name == "Strixhaven_ A Curriculum of Chaos (combined 2).md"


def test_books_folder_status(tmp_path):
    folder = tmp_path / "books"; folder.mkdir()
    (folder / "PHB.md").write_text("new"); (folder / "New Book.md").write_text("n")
    old = tmp_path / "old"; old.mkdir(); (old / "PHB.md").write_text("old")
    import hashlib
    src = [{"id": "1", "source_path": str(old / "PHB.md"), "source_name": "PHB.md", "content_hash": hashlib.sha256(b"old").hexdigest()}]
    missing, relink = folder_status(src, str(folder))
    assert missing == ["New Book.md"] and relink[0][1] == os.path.join(str(folder), "PHB.md")
    os.utime(folder / "PHB.md", (1, 1))   # older than the library's copy: still flagged as "not from your books folder"
    probs = book_status(src, books_folder=str(folder))["1"]
    assert any("books folder" in p for p in probs)


def test_counting_squares_is_not_a_roll():
    assert counting("5, 10, 15, 20, 25.") and counting("5, 15, 15, 20, 25")
    assert not counting("17 plus 6") and not counting("I rolled 5, 3 and 12")
    assert read_results("5, 10, 15, 20, 25.") == []


def test_two_numbers_added_as_damage():
    r = [x for x in read_results("Right, so can I have 12 plus 15 damage on Gerald?") if x["kind"] == "damage"]
    assert r and r[0]["total"] == 27


def _s(i, t, sp, text):
    return {"_edit_id": i, "start": t, "end": t + 1.5, "speaker_id": sp, "text": text}


def test_dm_number_after_what_did_it_roll_shield_and_miss():
    segs = [_s(1, 1564.5, "DM", "It slams down at you, and this is going to hit you."),
            _s(2, 1567.4, "Teo", "What did it roll?"), _s(3, 1569.3, "Teo", "22."), _s(4, 1570.7, "Teo", "Shield."),
            _s(5, 1573.1, "DM", "You're not hitting anything now, dragon."),
            _s(6, 1581.7, "DM", "doesn't quite get the job done.")]
    ev = [e for e in find_rolls(segs, dm={"DM"}) if e["check"][0] == "dm_attack"]
    assert ev and ev[0]["results"][0]["total"] == 22 and ev[0]["results"][0].get("dm_answer")
    assert ev[0]["shield"]["text"] == "Shield."
    assert detect_outcome(ev[0], segs)[0] == "fail"


def test_a_declared_attack_then_a_number_is_an_attack():
    segs = [_s(1, 100.0, "DM", "It deals 2d8."), _s(2, 120.0, "AN", "I'll take a swing at the mimic."),
            _s(3, 126.0, "AN", "Yeah, we're just going to go for the mimic."), _s(4, 130.0, "AN", "So, that's a 13."),
            _s(5, 140.0, "DM", "He hit Gerald.")]
    ev = find_rolls(segs, dm={"DM"})
    atk = [e for e in ev if e["check"][0] == "attack"]
    assert atk and atk[0]["results"][0]["total"] == 13 and "swing at the mimic" in atk[0]["context"]


def test_dm_row_and_notable_moments():
    rows = [{"kind": "dm_attack", "character": "Velmaris", "outcome": "fail", "shield": True, "start": 1564.5},
            {"kind": "roll", "role": "DM", "outcome": "pass", "nat": 20, "start": 50.0, "check_kind": "save"},
            {"kind": "roll", "character": "Velmaris", "outcome": "pass", "nat": 20, "nat_dice": 2, "start": 1335.0, "check_kind": "attack"},
            {"kind": "damage", "character": "Torvak", "damage": 31, "start": 1400.0}]
    stats = session_stats(rows)
    assert stats[DM_ROW]["attacks"] == 1 and stats[DM_ROW]["misses"] == 1 and stats[DM_ROW]["nat20"] == 1
    assert stats["Velmaris"]["missed_by_dm"] == 1 and stats["Velmaris"]["nat20"] == 2
    what = [m["what"] for m in notable_moments(rows)]
    assert any("two natural 20s" in w for w in what) and any("Shield" in w for w in what) and any("31 damage" in w for w in what)


def test_short_pieces_overlap_and_repeats_are_dropped():
    assert piece_windows(7.0) == [(0.0, 3.0), (1.5, 4.5), (3.0, 6.0), (4.5, 7.0)]
    p = join_pieces([{"text": "If you've got a 12."}, {"text": "if you've got a 12"}, {"text": "I want to take stuff from you"}])
    assert [x["text"] for x in p] == ["If you've got a 12.", "I want to take stuff from you"]
    vs = distinct_versions([{"label": "A", "segments": [{"text": "x"}]}, {"label": "D", "segments": [{"text": "x"}], "copy_only": True}])
    assert "same_as" not in vs[1]


def test_changed_words_are_marked():
    marks = changed_words("Essentially you if you've got a 12", [{"text": "Essentially you."}, {"text": "If you've got a 12. I want stuff"}])
    assert marks[0] == set() and marks[1] == {5, 6, 7}


def test_wheel_guard_and_ampersands():
    import pathlib
    src = pathlib.Path("app/main_window.py").read_text(encoding="utf-8")
    assert '"Import D&&D books…"' in src and '"D&&D books…"' in src and '"Campaign names && character sheets"' in src
    assert "install_wheel_guard" in pathlib.Path("app/main.py").read_text(encoding="utf-8")


def test_wheel_does_not_change_a_closed_list():
    from PySide6.QtWidgets import QApplication, QComboBox, QTableWidget
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtCore import QPoint, QPointF, Qt
    from app.wheel_guard import install
    app = QApplication.instance() or QApplication([])
    install(app)
    t = QTableWidget(30, 1); combo = QComboBox(); combo.addItems(["?", "Pass", "Fail"]); t.setCellWidget(0, 0, combo)
    t.resize(200, 120); t.show(); app.processEvents()
    ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(combo, ev)
    assert combo.currentIndex() == 0
    t.close()
