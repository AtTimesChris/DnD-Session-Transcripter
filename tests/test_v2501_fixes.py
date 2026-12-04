"""v2.50.1: one-word-differs likeness, stopping speaker identification, a row's own Asked for / Used, summaries,
the wheel beside an open list, empty Error columns."""
import json

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QTableWidget, QTableWidgetItem, QWidget


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _suggest(text):
    from app.name_review import NameIndex, find_suggestions
    idx = NameIndex([], book_names=[("Hall of Illusions", "W", "campaign"), ("Summoning the Unicorn", "W", "campaign")])
    low = {"hall", "house", "the", "we", "said", "of", "asking", "summoning", "and", "feel", "unicorn"}
    found = find_suggestions([{"_edit_id": 1, "start": 0, "speaker_id": "", "text": text}], idx, low, use_books=True,
                             skip_known=True)[0]
    return [f["options"][0] for f in found]


def test_one_word_differs_needs_a_like_word_or_a_capital():
    assert _suggest("So you're asking the unicorn?") == []
    assert _suggest("Asking the unicorn") == []                      # a capital at the start of a sentence says nothing
    assert _suggest("and you feel it's the unicorn") == []
    assert _suggest("The House of Illusions.") == ["Hall of Illusions"]   # unlike words, but "Illusions" is capitalised
    assert _suggest("we went to the hal of illusions") == ["Hall of Illusions"]   # no capital, but a like word


def test_speaker_identification_stops_without_a_result(app):
    from app.diarization import DiarizationWorker
    worker = DiarizationWorker("run", "rec", "nowhere.wav", "[]", "token")
    seen = []
    worker.finished.connect(lambda *a: seen.append("finished"))
    worker.failed.connect(lambda *a: seen.append("failed"))
    worker.cancelled.connect(lambda run: seen.append("cancelled " + run))
    worker.cancel()
    worker.run()
    assert seen == ["cancelled run"]


def _roll_dialog(overrides):
    from app.roll_finder import find_rolls
    from app.roll_finder_dialog import RollContext, RollFinderDialog
    lines = [("s0", "Make an attack roll."), ("s1", "That's a 13."), ("s1", "Can I have 27 damage on him?")]
    segments = [{"_edit_id": i, "start": 10.0 + i * 5, "end": 14.0 + i * 5, "speaker_id": s, "text": t}
                for i, (s, t) in enumerate(lines)]
    summary = {"weapons": [{"name": "Trident", "type": "Trident", "attack": 5, "equipped": True, "dice": "1d6",
                            "damage_bonus": 3}], "spells": ["Divine Smite"]}
    ctx = RollContext(
        data=lambda: {"events": find_rolls(segments, dm={"s0"}), "segments": segments, "taken": []},
        who=lambda sid: {"s0": "Pat", "s1": "Robin"}.get(sid, sid), role=lambda sid: "DM" if sid == "s0" else "Player",
        lookup=lambda sid: ("", None, "DM") if sid == "s0" else ("Mira", summary, ""),
        sheet_for=lambda c: (summary, ""), people=lambda: ["Mira"], speakers=lambda: [("s0", "Pat"), ("s1", "Robin")],
        overrides=lambda: dict(overrides), set_override=lambda k, f, v: overrides.__setitem__((k, f), v) if v else overrides.pop((k, f), None),
        save_log=lambda rows: None, apply_texts=lambda *a, **k: 0, play=None, pause=None, go_to=None, edit_players=None)
    return RollFinderDialog(ctx, lambda s: f"00:00:{int(s):02d}")


def test_a_later_row_has_its_own_asked_for_and_used(app):
    overrides = {}
    d = _roll_dialog(overrides)
    rows = [x for x in d.all_rows if x["type"] == "roll"]
    assert len(rows) >= 2 and rows[0]["key"] == rows[0]["key0"]
    first, later = rows[0], rows[-1]
    d._set_field(later["key"], "check", "Damage")
    d._set_field(later["key"], "used", "Divine Smite")
    rows = {x["key"]: x for x in d.all_rows if x["type"] == "roll"}
    assert rows[later["key"]]["check"][0] == "damage" and rows[later["key"]]["kind"] == "damage"
    assert rows[later["key"]]["used"] == "Divine Smite"
    assert rows[first["key"]]["check"] == first["check"] and rows[first["key"]]["used"] == ""
    d.close()


def test_campaign_rows_and_dm_label(app):
    from app.roll_finder import session_stats
    from app.roll_finder_dialog import SessionSummaryDialog, campaign_rows
    row = {"kind": "roll", "start": 5.0, "check": "STR check", "check_kind": "check", "character": "", "outcome": ""}
    rows = campaign_rows([("a", "Session 8.m4a", [dict(row, player="Speaker 05", role="Unknown")]),
                          ("b", "Session 9.m4a", [dict(row, player="Speaker 05", role="Unknown"),
                                                  dict(row, player="Pat", role="DM")])])
    stats = session_stats(rows)
    assert "Speaker 05 (Session 8)" in stats and "Speaker 05 (Session 9)" in stats and rows[0]["run"] == "a"
    dialog = SessionSummaryDialog(stats, rows=rows, dm_label="Pat (DM)")
    shown = {dialog.table.item(r, 0).text(): dialog.table.item(r, 0).data(Qt.UserRole) for r in range(dialog.table.rowCount())}
    assert shown["Pat (DM)"] == "DM"
    dialog.close()


def test_the_wheel_moves_an_open_list_with_the_pointer_elsewhere(app):
    from app.wheel_guard import install
    install(app)
    window = QWidget(); combo = QComboBox(window); combo.addItems(["a", "b", "c"]); window.resize(200, 120)
    other = QWidget(window); other.setGeometry(0, 60, 200, 60)
    window.show(); combo.showPopup(); app.processEvents()
    if app.activePopupWidget() is None:
        pytest.skip("no popup on this platform")
    # v2.60: the pointer well away from the open list (over the list the wheel now scrolls it: test_v260_fixes)
    event = QWheelEvent(QPointF(5, 5), QPointF(5000, 5000), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                        Qt.NoScrollPhase, False)
    QApplication.sendEvent(window.windowHandle(), event)   # as the system delivers it: Qt forwards it to the popup
    assert combo.view().currentIndex().row() == 1 and combo.currentIndex() == 0   # marked, not yet chosen
    combo.hidePopup(); window.close()


def test_error_column_is_hidden_until_there_is_an_error(app):
    from app.main_window import MainWindow
    table = QTableWidget(2, 2)
    for r in range(2):
        table.setItem(r, 1, QTableWidgetItem(""))
    MainWindow._hide_empty_column(table, 1)
    assert table.isColumnHidden(1)
    table.item(1, 1).setText("FFmpeg failed")
    MainWindow._hide_empty_column(table, 1)
    assert not table.isColumnHidden(1)
