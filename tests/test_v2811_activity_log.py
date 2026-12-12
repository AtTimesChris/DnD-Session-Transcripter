"""v2.81.1: actions and results in the log; spell slots without a total; an item used up stays 0."""
import logging

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QTabWidget, QVBoxLayout, QWidget)

from app.ddb_character import backup_parts, backup_text
from tests.test_v281_character_backup import full


@pytest.fixture
def lines():
    app = QApplication.instance() or QApplication([])
    from app.wheel_guard import WheelGuard
    got = []

    class Keep(logging.Handler):
        def emit(self, record):
            got.append(record.getMessage())
    logger = logging.getLogger("localsessionkeeper")
    keep, level = Keep(), logger.level
    logger.addHandler(keep); logger.setLevel(logging.INFO)
    guard = WheelGuard(app); app.installEventFilter(guard)
    yield got
    app.removeEventFilter(guard); logger.removeHandler(keep); logger.setLevel(level)


def test_slots_without_a_total_and_zero_items():
    p = full()
    p["data"]["spellSlots"] = [{"level": 1, "used": 1, "available": 0}, {"level": 2, "used": 1, "available": 3}]
    p["data"]["inventory"][-1]["quantity"] = 0
    b = backup_parts(p)
    text = backup_text(b, "spells")
    assert "level 1: 1  level 2" in text and "level 2: 1 of 3" in text
    assert "0 × Arrows" in backup_text(b, "inventory") and "1 × Backpack" in backup_text(b, "inventory")


def test_window_button_tick_tab_and_choice(lines):
    dlg = QDialog(); dlg.setWindowTitle("Made-up window"); box = QVBoxLayout(dlg)
    button, tick, combo, tabs, secret = QPushButton("&Do it"), QCheckBox("Short lines"), QComboBox(), QTabWidget(), QLineEdit()
    combo.addItems(["Hit", "Miss"]); tabs.addTab(QWidget(), "First"); tabs.addTab(QWidget(), "Second")
    for w in (button, tick, combo, tabs, secret):
        box.addWidget(w)
    dlg.show(); QTest.qWaitForWindowExposed(dlg)
    QTest.mouseClick(button, Qt.LeftButton)
    tick.setFocus(); QTest.keyClick(tick, Qt.Key_Space); QTest.keyClick(tick, Qt.Key_Space)
    QTest.mouseClick(tabs.tabBar(), Qt.LeftButton, pos=tabs.tabBar().tabRect(1).center())
    secret.setFocus(); QTest.keyClicks(secret, "swordfish")
    combo.showPopup(); QTest.keyClick(combo.view(), Qt.Key_Down); QTest.keyClick(combo.view(), Qt.Key_Return); QTest.qWait(20)
    dlg.accept()
    w = "QDialog (Made-up window)"
    for want in (f"Window opened | {w}", f"Clicked | {w} | Do it", f"Ticked | {w} | Short lines", f"Unticked | {w} | Short lines",
                 f"Tab | {w} | Second", f"Chosen | {w} | Miss", f"Window closed | {w} | accepted"):
        assert want in lines, (want, lines)   # other tests can leave a second filter on the shared QApplication
    assert not any("swordfish" in x for x in lines)


def test_menu_shortcut_and_message(lines):
    dlg = QDialog(); dlg.show()
    menu = QMenu(dlg); act = menu.addAction("Use &suggestions"); menu.popup(dlg.pos()); QTest.qWait(10)
    QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(act).center())
    assert "Menu | Use suggestions" in lines

    def answer():
        m = QApplication.activeModalWidget(); m.button(QMessageBox.Yes).click()
    QTimer.singleShot(50, answer)
    assert QMessageBox.question(dlg, "Keep?", "Line one\nline two") == QMessageBox.Yes
    assert "Message | question | Keep? | Line one line two" in lines
    assert "Message answered | Keep? | Yes" in lines
    dlg.close()


def test_saves_and_notes(lines, tmp_path):
    from app.database import Database
    from app.notices import notify
    db = Database(str(tmp_path / "t.sqlite"))
    cid = db.create_campaign("W", "", "")
    db.add_quest(cid, "Secret quest name")
    db.set_roll_override("r", "k|1", "outcome", "miss"); db.set_roll_override("r", "k|1", "outcome", "")
    notify("Bookmarked: 00:01:00.")
    assert "Saved | campaign created" in lines and "Saved | quest added" in lines
    assert "Roll choice | k|1 | outcome | miss" in lines and "Roll choice | k|1 | outcome | cleared" in lines
    assert any(x.startswith("Note | ") and "Bookmarked" in x for x in lines) and not any("Secret quest" in x for x in lines)
    db.close()


def test_a_save_that_fails_is_not_logged(lines, tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "t.sqlite")); db.close()
    with pytest.raises(Exception):
        db.create_campaign("W", "", "")
    assert "Saved | campaign created" not in lines
