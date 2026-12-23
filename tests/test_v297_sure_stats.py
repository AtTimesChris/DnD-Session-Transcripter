"""v2.97: the Stats table says per person how many rolls you checked, and can count only those (made-up rolls)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from app.roll_finder import session_stats, ticked_of


def row(who, total, checked, outcome="pass", t=1.0):
    return {"kind": "roll", "key": f"{who}{t}", "start": t, "check": "Attack roll", "check_kind": "attack", "player": "", "character": who, "role": "Player", "npc": "", "outcome": outcome, "nat": None, "nat_dice": 1,
            "total": total, "adv": "", "damage": None, "note": "", "text": str(total), "vs": "", "effect": "", "checked": checked, "die": None, "used": ""}


ROWS = [row("Thalia", 17, True, t=1), row("Thalia", 9, False, "fail", 2), row("Thalia", 12, False, t=3), row("Brakk", 20, True, t=4)]


def test_who_has_how_many_checked_rolls():
    got = ticked_of(ROWS); assert got["Thalia"] == (1, 3) and got["Brakk"] == (1, 1) and got[None] == (2, 4) and ticked_of([]) == {None: (0, 0)}


def test_the_table_can_count_only_checked_rolls(tmp_path):
    app = QApplication.instance() or QApplication([])
    from app import window_state
    window_state.configure(tmp_path / "w.ini")
    from app.roll_finder_dialog import SessionSummaryDialog
    w = SessionSummaryDialog(session_stats(ROWS), rows=ROWS)
    assert "Brakk 1 of 1" in w.sure.text() and "Thalia 1 of 3" in w.sure.text() and "a guide" in w.sure.text() and w.stats["Thalia"]["rolls"] == 3
    w.stat_ticked.setChecked(True); assert w.stats["Thalia"]["rolls"] == 1 and w.stats["Brakk"]["rolls"] == 1 and len(w.counted) == 2 and "Thalia 1 of 3" in w.sure.text()
    again = SessionSummaryDialog(session_stats(ROWS), rows=ROWS); assert again.stat_ticked.isChecked() and again.stats["Thalia"]["rolls"] == 1   # remembered
    again.stat_ticked.setChecked(False); assert again.stats["Thalia"]["rolls"] == 3
    SessionSummaryDialog({}, rows=[]); window_state._settings = None; app.processEvents()


def test_every_row_still_shows_when_it_opens(tmp_path):
    app = QApplication.instance() or QApplication([])
    from app.roll_finder_dialog import SessionSummaryDialog
    rows = [row(f"Hero number {n}", 10 + n, False, t=n) for n in range(8)]
    w = SessionSummaryDialog(session_stats(rows), rows=rows); w.show(); app.processEvents(); t = w.table
    assert t.rowViewportPosition(7) + t.rowHeight(7) <= t.viewport().height(); w.close()
