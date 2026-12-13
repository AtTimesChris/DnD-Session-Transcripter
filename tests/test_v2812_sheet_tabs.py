"""v2.81.2: custom backgrounds, worked-out uses, charges and features in Character history; clearer lists in the session note."""
from app.ddb_character import backup_parts, backup_text, summarize
from app.hp_said import hp_in
from tests.test_v281_character_backup import full


def test_custom_background_and_its_text():
    p = full()
    p["data"]["background"] = {"hasCustomBackground": True, "definition": None,
                               "customBackground": {"name": "Lamplighter", "description": "<p>You lit the&nbsp;lamps.</p><p>Every night.</p>"}}
    b = backup_parts(p)
    assert "Background: Lamplighter" in backup_text(b, "features")
    assert "You lit the lamps.\nEvery night." in backup_text(b, "description")


def test_uses_from_proficiency_and_ability():
    p = full()   # level 3: proficiency +2; DEX 14 + 2 = 16: +3
    rule = {"numberUsed": 1, "resetType": 2}
    p["data"]["actions"] = {"race": [
        {"name": "Plain", "limitedUse": {**rule, "maxUses": 4}},
        {"name": "Add prof", "limitedUse": {**rule, "maxUses": 0, "useProficiencyBonus": True, "proficiencyBonusOperator": 1}},
        {"name": "Times prof", "limitedUse": {**rule, "maxUses": 1, "useProficiencyBonus": True, "proficiencyBonusOperator": 2}},
        {"name": "Times dex", "limitedUse": {**rule, "maxUses": 1, "statModifierUsesId": 2, "operator": 2}},
        {"name": "Low stat", "limitedUse": {**rule, "maxUses": 1, "statModifierUsesId": 6, "operator": 2}},
        {"name": "Circle Spell: A"}, {"name": "Circle Spell: B"}, {"name": "Shout"}]}
    b = backup_parts(p)
    assert {u["name"]: u["max"] for u in b["uses"]} == {"Plain": 4, "Add prof": 2, "Times prof": 2, "Times dex": 3, "Low stat": 1}
    assert b["actions"] == ["Circle Spell options (2)", "Shout"]


def test_charges_and_features_are_listed():
    p = full()
    p["data"]["inventory"] += [
        {"id": 1, "definition": {"id": 1, "name": "Wand"}, "limitedUse": {"maxUses": 3, "numberUsed": 1, "resetType": "Dawn"}},
        {"id": 2, "definition": {"id": 2, "name": "Potion"}, "limitedUse": {"maxUses": 1, "numberUsed": 0, "resetType": "Consumable"}}]
    p["data"]["feats"] = [{"definition": {"name": "Alert", "categories": [{"tagName": "Origin"}]}},
                          {"definition": {"name": "Score rise", "categories": [{"tagName": "__INITIAL_ASI"}]}}]
    text = backup_text(backup_parts(p), "features")
    assert "Wand: 1 / 3, back at dawn" in text and "Potion" not in text
    assert "Feats: Alert" in text and "Score rise" not in text


def test_a_version_kept_before_shows_the_better_reading(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.character_history_dialog import CharacterHistoryDialog
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("W", "", "")
    p = full(); s = summarize(p); s["backup"]["background"] = ""
    db.save_character_snapshot(cid, "77", "https://www.dndbeyond.com/characters/77", s, p)
    dlg = CharacterHistoryDialog(db, cid, names={})
    assert "Background: Sailor" in dlg.parts["features"].toPlainText()
    dlg.close(); db.close()


def test_past_full_health_is_not_a_reading():
    assert hp_in("I had full health, but now I don't.") is None and hp_in("I was at full then.") is None
    assert hp_in("I'm at full.") == "full" and hp_in("I'm on 12 HP.") == 12


def test_damage_has_its_own_heading():
    from app.session_note import build_sections
    from tests.test_v272_notes import ROWS
    segs = [{"start": 1.0, "end": 2.0, "speaker_id": "S1", "text": "I'm on 12 HP."}]
    text = build_sections("S", {"S1": {"player": "Mo", "character": "Mira"}}, (), ROWS, segments=segs)["combat"]
    assert "- **Mira**: 12 at 0:00:01\n\nDamage dealt (totals said):\n- " in text and "Tov dealt 6 damage to Grik" in text
