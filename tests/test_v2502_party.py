"""v2.50.2: the party inventory on the character sheet, class features, "blade, song"."""
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _payload():
    return {"data": {"id": 7, "name": "Mira Vale", "campaign": {"id": 55}, "inventory": [], "modifiers": {},
                     "stats": [{"id": 2, "value": 16}, {"id": 4, "value": 16}], "feats": [],
                     "classes": [{"level": 3, "definition": {"name": "Wizard"}, "classFeatures": [
                         {"definition": {"name": "Bladesong", "requiredLevel": 3}},
                         {"definition": {"name": "Ability Score Improvement", "requiredLevel": 4}},
                         {"definition": {"name": "Extra Attack", "requiredLevel": 6}}]}]}}


def _party():
    ward = {"name": "Ward", "magic": True, "grantedModifiers": [
        {"type": "set", "subType": "armor-class", "value": 15}, {"type": "bonus", "subType": "armor-class", "value": 3}]}
    item = lambda i, definition, box=0, equipped=False, by=None: {"id": i, "definition": definition, "containerEntityId": box,
                                                                  "equipped": equipped, "equippedEntityId": by}
    pouch = {"name": "Pouch", "isContainer": True}
    return {"partyItems": [item(1, pouch), item(2, pouch), item(3, ward, box=1, equipped=True, by=7),
                           item(4, ward, box=1, equipped=True, by=8), item(5, {"name": "Rope"}, box=2)],
            "partyValues": [{"typeId": 8, "valueId": "1", "value": "Spare things"}, {"typeId": 8, "valueId": "2", "value": "Mira"},
                            {"typeId": 8, "valueId": "3", "value": "Ward of Mira"}]}


def test_party_items_a_character_equipped_count_on_their_sheet():
    from app.ddb_character import attach_party, campaign_of, changes, summarize
    payload = _payload()
    assert campaign_of(payload) == 55
    before = summarize(payload)
    assert before["ac_estimate"] == 13 and "party" not in before
    attach_party(payload, _party())
    after = summarize(payload)
    assert after["ac_estimate"] == 16 and any("Ward of Mira" in s for s in after["ac_steps"])   # another's item is not added
    assert after["party"]["equipped"] == [{"name": "Ward of Mira", "pouch": "Spare things"}]
    assert after["party"]["pouch"] == "Mira" and after["party"]["contents"] == [{"name": "Rope", "equipped": False}]
    assert after["features"] == ["Bladesong"]
    newer = dict(after, party=dict(after["party"], equipped=[]))
    assert "No longer equipped from the party inventory: Ward of Mira" in changes(after, newer)


def test_history_shows_a_folder_for_equipped_items_and_the_pouch(app, tmp_path):
    from app.character_history_dialog import CharacterHistoryDialog
    from app.database import Database
    from app.ddb_character import attach_party, summarize
    db = Database(str(tmp_path / "t.sqlite")); cid = db.create_campaign("C", "D&D 5e", "")
    payload = _payload(); attach_party(payload, _party())
    db.save_character_snapshot(cid, "7", "", summarize(payload))
    d = CharacterHistoryDialog(db, cid)
    folders = [d.party.topLevelItem(i) for i in range(d.party.topLevelItemCount())]
    assert [f.text(0) for f in folders] == ["Equipped by this character (1)", "Pouch “Mira” (1)"]
    assert folders[0].child(0).text(0).startswith("Ward of Mira") and "Bladesong" in d.detail.toPlainText()
    d.close()


@pytest.mark.parametrize("said,found", [("Also, by the way, I cast blade, song earlier.", True), ("I start bladesinging", True),
                                        ("Blade-song up", True), ("the blade sings through the air", False),
                                        ("his blade. Some noise", False)])
def test_bladesong_is_found_with_punctuation(said, found):
    from app.roll_finder_dialog import RollFinderDialog

    class Fake:
        segments = [{"start": 100.0, "text": said}]
    sheet = {"modifiers": {"INT": 3}, "features": ["Bladesong"]}   # v2.59: only a sheet with Bladesong gets it
    result = RollFinderDialog._bladesong(Fake(), {"start": 300.0, "end": 305.0}, sheet)
    assert bool(result) is found
    assert RollFinderDialog._bladesong(Fake(), {"start": 300.0, "end": 305.0}, {"modifiers": {"INT": 3}}) is None
