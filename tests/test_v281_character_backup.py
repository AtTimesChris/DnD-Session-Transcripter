"""v2.81: the whole character is kept with each D&D Beyond refresh and shown in Character history tabs."""
import copy

from app.ddb_character import summarize, changes, backup_parts, backup_text
from tests.test_v234_character_history import character


def full(**over):
    p = character(**over)
    d = p["data"]
    d.update({"id": 77, "currencies": {"gp": 120, "sp": 4, "cp": 0, "pp": 0, "ep": 0},
              "actions": {"class": [{"name": "Second Wind", "limitedUse": {"maxUses": 1, "numberUsed": 1, "resetType": 1}}],
                          "race": [{"name": "Lucky"}]},
              "spellSlots": [{"level": 1, "used": 1, "available": 2}, {"level": 2, "used": 0, "available": 0}],
              "deathSaves": {"failCount": 1, "successCount": 2, "isStabilized": False},
              "conditions": [{"id": 4, "level": 2}], "inspiration": True, "alignmentId": 2,
              "race": {"fullName": "Halfling", "racialTraits": [{"definition": {"name": "Brave"}}]},
              "background": {"definition": {"name": "Sailor"}}, "hair": "Brown", "age": "30",
              "traits": {"personalityTraits": "Hums sea songs.", "ideals": "", "bonds": "My ship."},
              "notes": {"backstory": "Lost at sea once.", "allies": None}})
    d["inventory"].append({"id": 500, "quantity": 1, "definition": {"id": 9, "name": "Backpack"}})
    d["inventory"].append({"id": 501, "quantity": 20, "containerEntityId": 500, "definition": {"id": 8, "name": "Arrows"}})
    d["customItems"] = [{"name": "Lucky coin", "quantity": 1}]
    d["classSpells"] = [{"characterClassId": 1, "spells": [{"definition": {"name": "Shield", "level": 1}, "prepared": True},
                                                          {"definition": {"name": "Light", "level": 0}}]}]
    return p


def test_backup_reads_each_part():
    b = backup_parts(full())
    assert b["currency"]["gp"] == 120 and b["inspiration"] is True and b["alignment"] == "Neutral Good"
    arrows = next(i for i in b["inventory"] if i["name"] == "Arrows")
    assert arrows["quantity"] == 20 and arrows["in"] == "Backpack"
    assert any(i.get("custom") for i in b["inventory"])
    assert b["uses"] == [{"name": "Second Wind", "from": "class", "used": 1, "max": 1, "reset": "short rest"}]
    assert b["slots"] == [{"level": 1, "used": 1, "available": 2}]
    assert b["conditions"] == ["Exhaustion 2"] and b["death_saves"]["passed"] == 2
    assert b["racial_traits"] == ["Brave"] and b["background"] == "Sailor"
    assert b["traits"] == {"Personality traits": "Hums sea songs.", "Bonds": "My ship."}
    assert b["notes"] == {"Backstory": "Lost at sea once."} and b["looks"] == {"Age": "30", "Hair": "Brown"}
    assert [s["name"] for s in b["spell_list"]] == ["Light", "Shield"]


def test_a_broken_part_does_not_stop_the_rest():
    p = full()
    p["data"]["currencies"] = "odd"
    b = backup_parts(p)
    assert "currency" not in b and b["background"] == "Sailor"


def test_tab_texts():
    b = backup_parts(full())
    inv = backup_text(b, "inventory")
    assert "120 gp" in inv and "In Backpack:" in inv and "20 × Arrows" in inv
    assert "Second Wind: 1 / 1, back on a short rest" in backup_text(b, "features")
    sp = backup_text(b, "spells")
    assert "level 1: 1 of 2" in sp and "Cantrips:" in sp and "Shield  (class, prepared)" in sp
    assert "Lost at sea once." in backup_text(b, "description")
    assert "Not recorded in this version" in backup_text(None, "inventory")


def test_changes_show_money_counts_and_notes():
    old = summarize(full())
    p = full()
    p["data"]["currencies"]["gp"] = 90
    p["data"]["inventory"][-1]["quantity"] = 12
    p["data"]["notes"]["backstory"] = "Lost at sea twice."
    diff = changes(old, summarize(p))
    assert any(d.startswith("Money 120 gp") and "90 gp" in d for d in diff)
    assert "Arrows 20 → 12" in diff and "Backstory changed on the sheet" in diff
    assert changes(old, copy.deepcopy(old)) == []
    old_style = dict(old); old_style.pop("backup")      # refreshes made before v2.81 are not compared
    assert changes(old_style, summarize(p)) == []


def test_full_data_kept_and_refreshed(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "D&D", "")
    url = "https://www.dndbeyond.com/characters/77"
    p = full(); s = summarize(p)
    assert db.save_character_snapshot(cid, "77", url, s, p)
    p2 = copy.deepcopy(p); p2["data"]["lastUpdate"] = "later"      # not in the summary: no new version, newest data kept
    assert not db.save_character_snapshot(cid, "77", url, copy.deepcopy(s), p2)
    snaps = db.character_snapshots(cid, "77")
    assert len(snaps) == 1 and snaps[0]["has_payload"]
    assert db.character_payload(snaps[0]["id"])["data"]["lastUpdate"] == "later"
    assert db.save_character_snapshot(cid, "77", url, dict(s, level=9))   # without data: still saved, marked as such
    assert db.character_snapshots(cid, "77")[0]["has_payload"] is False
    assert db.character_payload(db.character_snapshots(cid, "77")[0]["id"]) is None
    db.close()


def test_history_window_tabs(tmp_path, qtbot=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.database import Database
    from app.character_history_dialog import CharacterHistoryDialog
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "D&D", "")
    p = full(); db.save_character_snapshot(cid, "77", "https://www.dndbeyond.com/characters/77", summarize(p), p)
    dlg = CharacterHistoryDialog(db, cid, names={})
    assert "20 × Arrows" in dlg.parts["inventory"].toPlainText() and dlg.save_btn.isEnabled()
    dlg.close(); db.close()
