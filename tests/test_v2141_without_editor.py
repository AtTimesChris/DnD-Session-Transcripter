"""v2.141: the roll finder and What happened open without the editor on screen, with a playback bar on its player (made-up session)."""
import json

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest

from app.play_bar import PlayBar, clock
from tests.test_v2122_phone import app, phone, pump, window   # noqa: F401 (fixtures)

Playing, Paused = QMediaPlayer.PlaybackState.PlayingState, QMediaPlayer.PlaybackState.PausedState


@pytest.fixture
def main(phone):   # noqa: F811
    """The main window with one session, on nobody's phone."""
    w = phone.w; phone.saved = lambda: {s["_edit_id"]: s for s in json.loads(phone.db.conn.execute("SELECT segments_json FROM transcript_runs WHERE id=?", (phone.run,)).fetchone()[0])}
    run = next(dict(r) for r in phone.db.transcript_runs(phone.db.conn.execute("SELECT recording_id FROM transcript_runs WHERE id=?", (phone.run,)).fetchone()[0]) if r["id"] == phone.run)
    phone.open = lambda fn: w._open_beside(run, run["recording_id"], fn); phone.rec, phone.row = run["recording_id"], run
    yield phone


def finder(ph):
    ph.open(lambda e: e.roll_finder()); pump(lambda: ph.w._open_editors and getattr(ph.w._open_editors[0], "_roll_finder", None) is not None)
    return ph.w._open_editors[0], ph.w._open_editors[0]._roll_finder


def test_the_roll_finder_alone_saves_and_closes(main):
    ed, d = finder(main); assert d.isVisible() and not ed.isVisible()
    for _ in range(4):
        ed._aside_check()
    assert ed in main.w._open_editors                                             # while its window is open
    ed.apply_line_changes({"e0": "Other words here."}, ask=False); d.close()
    pump(lambda: not main.w._open_editors); assert main.saved()["e0"]["text"] == "Other words here."   # saved, and gone


def test_an_open_editor_stays_open(main):
    ed = main.w._show_editor(main.row, main.rec); e2, d = finder(main); assert e2 is ed and ed.isVisible() and ed._aside is None
    d.close(); QTest.qWait(50); assert ed in main.w._open_editors


def test_the_editor_can_be_brought_up(main):
    ed, d = finder(main); assert d.bar is None or d.bar.editor.text()
    main.w._show_editor(main.row, main.rec); assert ed.isVisible()                # opened from the main window: the same one
    ed._aside_check(); assert not ed._aside.isActive(); d.close(); QTest.qWait(50); assert ed in main.w._open_editors


def test_two_windows_of_one_session(main):
    main.open(lambda e: e.points_window()); pump(lambda: main.w._open_editors and getattr(main.w._open_editors[0], "_points_win", None)); ed = main.w._open_editors[0]; p = ed._points_win
    s = finder(main)[1]; assert p.isVisible() and s.isVisible() and not ed.isVisible() and len(main.w._open_editors) == 1
    p.close(); [ed._aside_check() for _ in range(3)]; assert ed in main.w._open_editors    # the other one is still open
    s.close(); pump(lambda: not main.w._open_editors)


def test_what_could_not_be_saved_is_shown(main, monkeypatch):
    ed, d = finder(main); d.close(); real = ed.done; monkeypatch.setattr(ed, "done", lambda r: None)
    ed.close(); assert ed.isVisible() and ed in main.w._open_editors; monkeypatch.setattr(ed, "done", real)


def test_the_program_closes_it_too(main):
    ed, d = finder(main); ed.apply_line_changes({"e0": "Changed again."}, ask=False); ed.close()
    assert not main.w._open_editors and main.saved()["e0"]["text"] == "Changed again." and not d.isVisible()


def test_one_the_phone_opened_is_taken_over(main, monkeypatch):
    monkeypatch.setattr(main.w, "_phone", main.page, raising=False); main.page.desk._editor(main.run); assert main.w._open_editors[0].isMinimized()
    ed, d = finder(main); assert not ed.isVisible() and d.isVisible(); main.page.desk._let_go(); assert ed in main.w._open_editors and d.isVisible()
    d.close(); pump(lambda: not main.w._open_editors)


# ---- the bar
class Player(QObject):
    positionChanged, durationChanged, playbackStateChanged = Signal(int), Signal(int), Signal(object)
    at, state = 60000, Paused

    def position(self): return self.at
    def duration(self): return 3600000
    def playbackState(self): return self.state


def test_the_bar(app):   # noqa: F811
    p, did, rate = Player(), [], [1.0]

    def speed(step):
        rate[0] += step * 0.25; return rate[0]
    b = PlayBar(p, lambda: did.append("toggle"), lambda ms: did.append(ms), speed, lambda: did.append("editor")); b.resize(700, 30); b.show(); app.processEvents()
    assert b.time.text() == "0:01:00 / 1:00:00" and b.slider.value() == 60000 and b.play.text() == "▶ Play" and clock(None) == "0:00:00"
    b.back.click(); b.on.click(); b.play.click(); b.editor.click(); assert did == [55000, 65000, "toggle", "editor"]
    p.at = 2000; b.back.click(); assert did[-1] == 0
    b.faster.click(); assert b.rate.text() == "1.25x"; b.slower.click(); assert b.rate.text() == "1.00x"
    p.state = Playing; p.playbackStateChanged.emit(Playing); p.at = 90000; p.positionChanged.emit(90000); assert b.play.text() == "⏸ Pause" and b.slider.value() == 90000
    QTest.mouseClick(b.slider, Qt.LeftButton, pos=b.slider.rect().center()); assert abs(did[-1] - 1800000) < 60000   # a click goes there
    assert all(w.focusPolicy() == Qt.NoFocus for w in (b.back, b.play, b.on, b.slider, b.editor)); b.close()


def test_going_on_past_the_piece_that_plays(main):
    ed, d = finder(main); ed.segment_stop_ms = 9000; ed._bar_seek(4000); assert ed.segment_stop_ms == 9000
    ed._bar_seek(9500); assert ed.segment_stop_ms is None; d.close()
