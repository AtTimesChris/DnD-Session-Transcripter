"""v2.83: Match voices one player at a time, and a line's player set by hand (made-up names)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
PEOPLE = [("Ann", "S1"), ("Bob", "S2"), ("Cat", "S3")]


def rows():
    def line(i, was, who, to, score):
        return {"edit_id": f"e{i}", "was": was, "to": to, "person": who, "score": score, "start": float(i), "end": i + 1.0, "text": f"line {i}"}
    return [line(1, "S1", "Bob", "S2", .95), line(2, "S3", "Bob", "S2", .85), line(3, "S2", "Ann", "S1", .99), line(4, "", "Cat", "S3", .97)]


def window(store=None):
    from app.review_windows import VoiceMatchDialog
    store = rows() if store is None else store
    return VoiceMatchDialog(lambda level: [c for c in store if c["score"] >= level], "Summary.", lambda sid: sid, str, None, None, people=PEOPLE)


def choose_player(dlg, name):
    dlg.player.setCurrentIndex(dlg.player.findData(name))


def test_everyone_then_one_player():
    dlg = window()
    assert dlg.player.currentText() == "Everyone (3)" and set(dlg.changes()) == {"e1", "e3", "e4"}
    choose_player(dlg, "Ann")   # becomes hers (e3) and stops being hers (e1)
    assert set(dlg.changes()) == {"e1", "e3"} and "→ 1, ← 1" in dlg.player.currentText()
    dlg.level.setCurrentIndex(1); choose_player(dlg, "Bob")
    assert dlg.player.currentData() == "Bob" and set(dlg.changes()) == {"e1", "e2", "e3"}


def test_unticked_lines_and_players_by_hand_are_remembered():
    dlg = window()
    dlg.table.item(0, 0).setCheckState(Qt.Unchecked)
    choose_player(dlg, "Cat"); choose_player(dlg, "")
    assert set(dlg.changes()) == {"e3", "e4"}
    dlg.table.selectRow(0); dlg.give.setCurrentIndex(2); dlg._give()   # gives e1 to Cat and ticks it again
    assert dlg.changes()["e1"] == ("S1", "S3") and dlg.table.item(0, 3).text() == "you"
    choose_player(dlg, "Cat")
    assert set(dlg.changes()) == {"e1", "e4"}
    choose_player(dlg, ""); dlg.table.selectRow(0); dlg.give.setCurrentIndex(0); dlg._give()
    assert "e1" not in dlg.changes()   # the speaker it already has: nothing to change


def test_apply_and_stay_open_lists_what_is_left():
    store = rows(); dlg = window(store); got = []

    def apply(changes):
        got.append(changes)
        store[:] = [c for c in store if c["edit_id"] not in changes]
    dlg.apply_now.connect(apply)
    choose_player(dlg, "Cat"); dlg._apply_stay()
    assert got == [{"e4": ("", "S3")}] and len(dlg.all_rows) == 2 and dlg.player.currentText() == "Everyone (2)"
