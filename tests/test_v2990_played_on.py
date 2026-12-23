"""v2.99: a played-on date later than the recording's own file is marked, with the likely date one click away."""
import pytest

from app.session_list import likely_day, played_too_late, sort_value
from test_v266_main_window import _session, app, window  # noqa: F401


@pytest.mark.parametrize("made, day", [
    ("2026-03-08T01:55:30+01:00", "2026-03-07"), ("2026-03-08T05:59:00", "2026-03-07"), ("2026-03-08T06:00:00", "2026-03-08"),
    ("2026-03-08 23:10:00", "2026-03-08"), ("2026-03-08", "2026-03-08"), ("2026-03-01T00:20:00", "2026-02-28"), ("", None), (None, None), ("no", None)])
def test_likely_day(made, day):
    assert likely_day(made) == day


def test_too_late_only_after_the_file():
    made = "2026-03-08T01:55:30"
    assert played_too_late("2026-03-22", made) == "2026-03-07"
    assert played_too_late("2026-03-08", made) is None and played_too_late("2026-02-01", made) is None
    assert played_too_late("", made) is None and played_too_late("2026-03-22", "") is None
    assert sort_value("played", {"played_on": "", "file_modified": made}) == "2026-03-07"


def _made(db, rid, when):
    db.conn.execute("UPDATE recordings SET file_modified=? WHERE id=?", (when, rid)); db.conn.commit()


def test_marked_and_put_right_with_one_click(window, app):
    from app.main_window import COL_PLAYED
    w, db, tmp = window
    rid, _ = _session(w, db, tmp); other, _ = _session(w, db, tmp, "DnD Probe Night 4.wav")
    for r in (rid, other):
        _made(db, r, "2026-03-08T01:55:30"); db.set_recording_played_on(r, "2026-03-22")
    w.refresh_recordings()
    t = w.recording_table
    assert all(t.item(r, COL_PLAYED).text() == "⚠ 22 Mar 2026" and "7 Mar 2026" in t.item(r, COL_PLAYED).toolTip() for r in range(2))
    assert db.get_recording(rid)["played_on"] == "2026-03-22"   # nothing changes by itself
    t.selectAll(); w._update_session_panel(); app.processEvents()
    shown = w._played_shown
    assert not w.played_accept_btn.isHidden() and w.played_accept_btn.text() == "✓ Use 7 Mar 2026" and "8 Mar 2026" in w.session_played_label.text()
    w.played_accept_btn.click(); app.processEvents()
    days = {r: db.get_recording(r)["played_on"] for r in (rid, other)}
    assert days.pop(shown) == "2026-03-07" and list(days.values()) == ["2026-03-22"]   # only the session named under the list


def test_the_suggestion_is_the_evening_before(window, app):
    from app.main_window import COL_PLAYED
    w, db, tmp = window
    rid, _ = _session(w, db, tmp); _made(db, rid, "2026-03-08T01:55:30"); w.refresh_recordings()
    assert w.recording_table.item(0, COL_PLAYED).text() == "7 Mar 2026?"
    w.recording_table.selectRow(0); app.processEvents()
    assert w.played_accept_btn.text() == "✓ Use this date"
    w.played_accept_btn.click(); assert db.get_recording(rid)["played_on"] == "2026-03-07"
    app.processEvents(); assert w.played_accept_btn.isHidden()


def test_the_date_window_says_so_at_once(window, app, monkeypatch):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QDialog
    w, db, tmp = window
    rid, _ = _session(w, db, tmp); _made(db, rid, "2026-03-08T20:00:00"); w.refresh_recordings(); w.recording_table.selectRow(0)
    seen = []

    def run(dlg):
        seen.append(dlg._date_note.text()); dlg._date_edit.setDate(QDate(2026, 3, 22)); seen.append(dlg._date_note.text()); return QDialog.Rejected
    monkeypatch.setattr(QDialog, "exec", run); w.set_selected_played_on()
    assert not seen[0].startswith("⚠") and seen[1].startswith("⚠") and not db.get_recording(rid)["played_on"]
