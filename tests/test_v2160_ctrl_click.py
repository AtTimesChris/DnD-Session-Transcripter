"""v2.160: Ctrl-click in the editor keeps every line you chose, a shortcut with Ctrl leaves the line it went to selected, a session note that is renamed or
merged is compared in the log, and two tests of v2.155 that looked at the code are done for real. Made-up names and lines."""
import json
import logging

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import obsidian, session_note
from tests.test_v2122_phone import app, phone, roll, window   # noqa: F401
from tests.test_v2155_phone_and_rolls import made, seg   # noqa: F401
from tests.test_v2158_phone_many import three   # noqa: F401

NONE, CTRL, SHIFT = Qt.NoModifier, Qt.ControlModifier, Qt.ShiftModifier


@pytest.fixture
def lines(made):   # noqa: F811
    db, session, editor = made; camp = db.create_campaign("One", "D&D 5e", ""); _r, run = session(camp, 0, [seg(i, "P1", f"Line number {i} here.") for i in range(6)])
    ed = editor(run, camp); ed.activateWindow(); QTest.qWait(200); return ed


def number(ed, row, keys=NONE):
    h = ed.table.verticalHeader(); QTest.mouseClick(h.viewport(), Qt.LeftButton, keys, QPoint(5, h.sectionViewportPosition(row) + 8)); QTest.qWait(30); return chosen(ed)


def text(ed, row, keys=NONE):
    QTest.mouseClick(ed._cw(row, 3).viewport(), Qt.LeftButton, keys, QPoint(8, 8)); QTest.qWait(30); return chosen(ed)


def chosen(ed):
    return sorted({i.row() for i in ed.table.selectionModel().selectedRows()})


# ---- Ctrl-click
def test_ctrl_click_on_the_row_numbers(lines):
    assert number(lines, 1) == [1] and number(lines, 3, CTRL) == [1, 3] and number(lines, 4, CTRL) == [1, 3, 4]
    assert number(lines, 3, CTRL) == [1, 4] and number(lines, 3, CTRL) == [1, 3, 4]      # and off and on again
    assert number(lines, 2) == [2] and number(lines, 4, SHIFT) == [2, 3, 4]


def test_ctrl_click_on_the_text_and_both_mixed(lines):
    assert text(lines, 1) == [1] and text(lines, 3, CTRL) == [1, 3] and number(lines, 4, CTRL) == [1, 3, 4] and text(lines, 0, CTRL) == [0, 1, 3, 4]
    assert text(lines, 2) == [2]


@pytest.mark.parametrize("start", ["list", "text"])
@pytest.mark.parametrize("keys", ["Ctrl+F9", "Ctrl+Shift+F9"])
def test_a_shortcut_with_ctrl_selects_the_line_it_goes_to(lines, start, keys):
    ed = lines; t = ed.table; t.setCurrentCell(1, 3); (t if start == "list" else ed._cw(1, 3)).setFocus()
    for go in (lambda: t.setCurrentCell(2, 3), lambda: ed._text_step(ed._row_edit_id(2), 1)):
        s = QShortcut(QKeySequence(keys), ed, activated=go); QTest.keyClick(QApplication.focusWidget(), Qt.Key_F9, CTRL | SHIFT if "Shift" in keys else CTRL); s.setEnabled(False); s.deleteLater(); QTest.qWait(30)
        assert chosen(ed) == [t.currentRow()]
    assert t.currentRow() == 3


def test_several_lines_stay_chosen_while_ctrl_is_held_for_a_command(lines):
    number(lines, 1); number(lines, 3, CTRL); got = []
    lines.mark_quote = lambda: got.append(chosen(lines)); QTest.keyClick(lines.table, Qt.Key_Q, CTRL | SHIFT); assert got == [[1, 3]]


# ---- a session note renamed or merged is compared
@pytest.fixture
def said():
    got = []; keep = logging.Handler(); keep.emit = lambda r: got.append(r.getMessage()); log = logging.getLogger("localsessionkeeper"); was = log.level; log.addHandler(keep); log.setLevel(logging.INFO)
    yield got
    log.removeHandler(keep); log.setLevel(was)


def notes(folder):
    old, new = folder / "Sessions" / "Night One.md", folder / "Sessions" / "The Ferry.md"; old.parent.mkdir(); (folder / "Transcripts").mkdir()
    for p in (old, new): session_note.write_session_note(p, p.stem, "Camp", "2026-01-02", {"rolls": "one"})
    old.write_text(old.read_text(encoding="utf-8") + "I liked the ferry.\n", encoding="utf-8"); (folder / "Transcripts" / "Night One - transcript.md").write_text("x", encoding="utf-8")
    return old, new


def same(message):
    parts = [p.split("should ")[1].split(", is ") for p in message.split(" | ")[2:]]; assert parts; return all(a == b for a, b in parts)


def test_a_renamed_note_is_compared(tmp_path, said, monkeypatch):
    old, new = notes(tmp_path); new.unlink()
    obsidian.move_session_note({"old": old, "new": new, "how": "rename"}); m, = (x for x in said if x.startswith("Came out | Session note renamed")); assert same(m) and "ferry" not in m.lower()
    assert any(x.startswith("Obsidian session note: rename done after the title changed") for x in said)
    real = type(old).rename; monkeypatch.setattr(type(old), "rename", lambda self, to: (real(self, to), to.write_text("empty", encoding="utf-8"))[0]); said.clear()   # broken: the words are gone
    obsidian.move_session_note({"old": new, "new": old, "how": "rename"}); assert not same(next(x for x in said if x.startswith("Came out")))


def test_merged_notes_are_compared(tmp_path, said, monkeypatch):
    old, new = notes(tmp_path); keep = [p.read_text(encoding="utf-8") for p in (old, new)]
    obsidian.move_session_note({"old": old, "new": new, "how": "merge"}); m, = (x for x in said if x.startswith("Came out | Session notes merged")); assert same(m) and "ferry" not in m.lower()
    for p, words in zip((old, new), keep): p.write_text(words, encoding="utf-8")
    said.clear(); monkeypatch.setattr(obsidian, "write_whole", lambda p, t: p.write_text(t.replace("I liked the ferry.", ""), encoding="utf-8"))   # broken: your words are lost
    obsidian.move_session_note({"old": old, "new": new, "how": "merge"}); assert not same(next(x for x in said if x.startswith("Came out")))


# ---- the phone, for real (was: a word looked for in the page's code)
def test_damaged_and_a_long_note_from_the_phone(phone):   # noqa: F811
    note = "The troll swings, and the bridge gives way. " * 60
    d = phone.call("save", edit_id="e11", a={"check": "Attack roll", "who": "Mira", "total": 21, "outcome": "pass", "effect": "hurt", "note": note}); own = roll(d, lambda r: r["key"] == d["at"])["own"]
    kept = json.loads(phone.db.roll_overrides(phone.run)[own, "added"]); assert kept["effect"] == "hurt" and kept["note"] == note.strip() and len(note) > 2000
    a = phone.call("form", key=d["at"])["a"]; assert a["effect"] == "hurt" and a["note"] == note.strip()


def test_the_page_shows_damaged(three):   # noqa: F811
    ph, b = three, three.b; run = ph.runs["Session 2"]
    ph.db.set_roll_override(run, "added|1", "added", json.dumps({"check": "Attack roll", "who": "Mira", "total": 21, "outcome": "pass", "effect": "hurt", "edit_id": "2e3", "start": 23.0, "end": 24.5, "text": "Yes."}))
    b.js("[...document.querySelectorAll('.item .open')].find(x=>x.querySelector('b').textContent==='Session 2').click()"); b.tap("Table"); b.until("[...document.querySelectorAll('td')].some(x=>x.textContent.includes('damaged'))")


def test_the_book_page_reader_still_reads_the_description():
    from app.reference_library import _parse_ddb_html
    meta = _parse_ddb_html('<html><head><meta property="og:description" content="A &amp; B"><meta name="author" content="x"></head><body><h1>T</h1><a href="/y">y</a></body></html>').meta
    assert meta == {"og:description": "A & B", "author": "x"}
