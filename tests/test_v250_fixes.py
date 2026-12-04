"""v2.50: queue duplicates and removal, Find, open-list wheel, one-word-differs, spell sheet, AC, folder, voices."""
import json
import os


def test_queue_does_not_add_the_same_task_twice_and_can_remove_one(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("C", "D&D 5e", "")
    f = tmp_path / "a.m4a"; f.write_bytes(b"x")
    rid = db.import_recording(cid, str(f)) if hasattr(db, "import_recording") else None
    if rid is None:   # the import helper's name differs between versions: add the row directly
        import uuid
        rid = str(uuid.uuid4())
        db.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,status,imported_at) VALUES(?,?,?,?,?,?)",
                        (rid, cid, str(f), "a.m4a", "Imported", "2026-01-01"))
    t1 = db.add_processing_task(rid, "transcribe")
    assert t1 and db.add_processing_task(rid, "transcribe") is None
    assert db.add_processing_task(rid, "diarize")
    db.update_processing_task(t1, "Running")
    assert db.add_processing_task(rid, "transcribe") is None      # running counts too
    assert not db.remove_processing_task(t1)                       # a running task is never removed
    d = [t for t in db.queued_processing_tasks() if t["task_type"] == "diarize"][0]
    assert db.remove_processing_task(d["id"]) and len(db.queued_processing_tasks()) == 1


def test_the_word_that_differs_must_be_ordinary():
    from app.name_review import NameIndex, find_suggestions
    idx = NameIndex([], book_names=[("Hall of Illusions", "W", "campaign"), ("Kettlesteam the Kenku", "W", "campaign")])
    low = {"hall", "house", "the", "we", "said", "of"}
    find = lambda t: [(f["heard"], f["options"][0]) for f in find_suggestions(
        [{"_edit_id": 1, "start": 0, "speaker_id": "", "text": t}], idx, low, use_books=True, skip_known=True)[0]]
    assert find("The House of Illusions.") == [("House of Illusions", "Hall of Illusions")]
    assert find("We said the Kenku is here.") == []


def test_a_spell_in_used_is_not_compared_with_the_equipped_weapon():
    from app.roll_finder import sheet
    summary = {"weapons": [{"name": "Scimitar", "type": "Scimitar", "attack": 6, "equipped": True, "dice": "1d6", "damage_bonus": 3}],
               "spells": ["Chromatic Orb"], "spellcasting": [{"attack": 7, "dc": 15}]}
    info = sheet(summary, ("unknown", None), "Chromatic Orb", {"kind": "d20", "total": 20})
    assert "Scimitar" not in info["label"] and "spell attack" in info["label"]
    info = sheet(summary, ("unknown", None), "I swing my scimitar", {"kind": "d20", "total": 15})
    assert "Scimitar" in info["label"]


def test_ac_bonus_from_an_ability():
    from app.ddb_character import armour_class
    data = {"inventory": []}
    mods = [{"type": "bonus", "subType": "armor-class", "value": None, "fixedValue": None, "statId": 4, "componentId": 1, "_source": "Mage Armour"}]
    ac, steps = armour_class(data, {"STR": 8, "DEX": 16, "CON": 12, "INT": 16, "WIS": 10, "CHA": 10}, mods)
    assert ac == 16 and any("INT 3" in s for s in steps)


def test_books_folder_includes_subfolders(tmp_path):
    from app.book_manager import folder_status, book_folder_files
    (tmp_path / "5e").mkdir(); (tmp_path / "5e" / "Book A.md").write_text("a"); (tmp_path / "Book B.md").write_text("b")
    assert set(book_folder_files(str(tmp_path))) == {"book a.md", "book b.md"}
    missing, relink = folder_status([{"id": "1", "source_path": "C:/elsewhere/Book A.md", "source_name": "Book A.md"}], str(tmp_path))
    assert missing == ["Book B.md"] and relink[0][1] == os.path.join(str(tmp_path), "5e", "Book A.md")


def test_new_campaign_without_names_gets_voices_from_other_campaigns(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    a = db.create_campaign("A", "", ""); b = db.create_campaign("B", "", "")
    db.save_voiceprints(a, "run1", [{"name": "Pat", "role": "Player", "vector": [1.0, 0.0], "seconds": 30}])
    got = db.voiceprints(b, share_across=True)
    assert [p["name"] for p in got] == ["Pat"]
    assert db.voiceprints(b, share_across=False) == []


def test_open_list_wheel_moves_the_marked_choice():
    """v2.60: with the pointer off the open list (the pointer over it scrolls the list: test_v260_fixes)."""
    from PySide6.QtWidgets import QApplication, QComboBox
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtCore import QPoint, QPointF, Qt
    from app.wheel_guard import install
    app = QApplication.instance() or QApplication([])
    install(app)
    combo = QComboBox(); combo.addItems(["?", "Pass", "Fail"]); combo.show(); combo.showPopup(); app.processEvents()
    view = combo.view(); view.setCurrentIndex(view.model().index(0, 0))
    off = QPointF(view.viewport().mapToGlobal(QPoint(0, 0))) + QPointF(5000, 5000)   # far off the list
    ev = QWheelEvent(QPointF(5, 5), off, QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(view.viewport(), ev)
    assert view.currentIndex().row() == 1
    combo.hidePopup(); combo.close()
