"""v2.82 (N74): Your changes shows every field of a roll added by hand. Made-up names."""
import json

from app.manual_roll import fields_text


def test_every_filled_field_is_shown():
    a = {"check": "attack", "total": 17, "die": 12, "who": "Mira", "target": "Goblin 2", "used": "Longsword", "adv": "adv",
         "outcome": "pass", "damage": {"total": 8, "type": "slashing"}, "note": "said  twice", "start": 1.0, "end": 2.0,
         "edit_id": "x", "lines": [1, 2], "checked": True, "nat": None}
    text = fields_text(a)
    assert text.startswith("attack 17 (die 12) · Who: Mira · Target: Goblin 2 · Used: Longsword · Adv / Dis: adv · Pass / fail: pass")
    assert "Damage: total 8, type slashing" in text and "Note: said twice" in text
    assert "edit_id" not in text and "1.0" not in text and "checked" not in text


def test_little_or_odd_input():
    assert fields_text({}) == "roll" and fields_text(None) == "roll"
    assert fields_text({"check": "save", "nat": 20, "estimated": True}) == "save · natural 20 · estimated"


def test_your_changes_window_uses_it(qtbot=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.roll_finder_dialog import YourChangesDialog
    item = {"key": "added|1", "field": "added", "value": json.dumps({"check": "save", "total": 14, "who": "Tok", "note": "late"}),
            "row": None, "when": "", "t": 10.0}
    d = YourChangesDialog([item], lambda t: "0:00:10.000")
    assert d.table.item(0, 4).text() == "save 14 · Who: Tok · Note: late"
    d.close()
