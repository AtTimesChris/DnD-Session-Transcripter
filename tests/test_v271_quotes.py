"""v2.71: notable quotes: suggestions, storage, the Quotes window and keeping a line from the editor. Made-up names only."""
import json

import pytest

from app.quotes import clock, quotes_markdown, suggest_quotes


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def seg(t, sid, text, i, reviewed=True, end=None):
    return {"start": float(t), "end": float(end if end is not None else t + 2), "speaker_id": sid, "text": text, "_edit_id": i,
            "speaker_confirmed": reviewed}


LINES = [seg(10, "s1", "I would like to lick the door, please.", "a"),
         seg(13, "s2", "Ha ha ha!", "b"), seg(14, "s0", "That's a quote, write that down.", "c"), seg(15, "s3", "Oh my god.", "d"),
         seg(40, "s2", "I rolled a 17 plus 5 on the stealth check.", "e"), seg(43, "s1", "Ha ha!", "f"),
         seg(60, "s0", "You walk into the tavern and it is very quiet tonight.", "g"),
         seg(80, "s3", "Never trust a goat wearing a tiny crown.", "h", reviewed=False), seg(83, "s1", "Wow, brilliant!", "i"),
         seg(300, "s2", "Never trust a goat wearing a tiny crown.", "j"),
         seg(400, "s1", "Okay.", "k"), seg(402, "s2", "Ha ha.", "l")]


def test_suggestions_are_lines_the_table_reacted_to():
    got = suggest_quotes(LINES)
    ids = [q["edit_id"] for q in got]
    assert ids[0] == "a" and "someone called it a quote" in got[0]["why"] and "laughter after it" in got[0]["why"]
    assert "h" in ids and "said again later" in next(q for q in got if q["edit_id"] == "h")["why"]
    assert not next(q for q in got if q["edit_id"] == "h")["reviewed"]
    assert "e" not in ids            # a line about a roll is not a quote, whatever the table did
    assert "g" not in ids            # nobody reacted
    assert "c" not in ids and "b" not in ids and "k" not in ids      # the reactions themselves, and a one-word line
    assert [q["edit_id"] for q in suggest_quotes(LINES, kept=["a"], dismissed=["h"])][:1] != ["a"]
    assert "a" not in [q["edit_id"] for q in suggest_quotes(LINES, kept=["a"])]


def test_quotes_as_text():
    text = quotes_markdown([{"start": 3725, "speaker_name": "Robin", "text": "Never  trust a goat.", "note": "at the fair"},
                            {"start": 10, "speaker_name": "", "text": "First.", "note": ""}], "Session 1")
    lines = text.splitlines()
    assert lines[0] == "## Quotes: Session 1" and lines[2] == "> “First.”" and lines[3] == "> — Unknown, 0:00:10"
    assert "> — Robin, 1:02:05 · at the fair" in lines and clock(59) == "0:00:59"
    assert "No quotes kept yet." in quotes_markdown([])


def test_quotes_are_stored_per_recording(tmp_path):
    from app.database import Database
    db = Database(str(tmp_path / "q.sqlite3"))
    a = db.add_quote("rec1", "run1", "e1", 10, 12, "s1", "Robin", "I lick the door.", "at the inn")
    assert db.add_quote("rec1", "run2", "e1", 11, 13, "s1", "Sam", "I lick the door!") == a     # the same line: kept once, brought up to date
    db.add_quote("rec1", "run1", "e2", 5, 6, "s2", "Pat", "Earlier line.")
    db.add_quote("rec2", "run9", "e1", 1, 2, "s1", "Robin", "Another session.")
    got = db.quotes("rec1")
    assert [q["text"] for q in got] == ["Earlier line.", "I lick the door!"] and got[1]["speaker_name"] == "Sam"
    assert got[1]["note"] == "at the inn"                # the note is kept when the line is kept again
    db.set_quote_note(a, "new note"); assert db.quotes("rec1")[1]["note"] == "new note"
    db.remove_quote(a); assert [q["text"] for q in db.quotes("rec1")] == ["Earlier line."] and len(db.quotes("rec2")) == 1


def test_quotes_window_keeps_dismisses_and_copies(app, tmp_path):
    from app.database import Database
    from app.quotes_window import QuotesDialog, DISMISSED_KEY
    db = Database(str(tmp_path / "w.sqlite3"))
    played, went = [], []
    win = QuotesDialog(db, "rec1", "run1", lambda: LINES, lambda sid: {"s1": "Robin", "s3": "Sam"}.get(sid, sid),
                       play=lambda a, b: played.append((a, b)), go_to=went.append, session="Session 1")
    assert win.sug.rowCount() >= 2 and win.sug.item(0, 2).text().startswith("I would like to lick")
    assert win.sug.item(0, 1).text() == "Robin ✓"
    win.sug.selectRow(0); win.keep_current()
    assert win.kept.rowCount() == 1 and win.kept.item(0, 1).text() == "Robin" and "Kept (1)" == win.kept_box.title()
    assert "a" not in [s["edit_id"] for s in win.items]
    win.kept.selectRow(0); win.kept.item(0, 4).setText("at the haunted door")   # v2.73: the Note column moved (Said was added)
    assert db.quotes("rec1")[0]["note"] == "at the haunted door"
    first = win.items[0]["edit_id"]; win.sug.selectRow(0); win.dismiss_current()
    assert first not in [s["edit_id"] for s in win.items] and first in json.loads(db.meta_get(DISMISSED_KEY.format("rec1")))
    win._play(win._kept_item()); win._go(win._kept_item())
    assert played == [(10.0, 12.0)] and went == ["a"]
    win.copy_text()
    from PySide6.QtWidgets import QApplication
    assert "at the haunted door" in QApplication.clipboard().text()
    win.remove_current(); assert win.kept.rowCount() == 0 and db.quotes("rec1") == []
    win.close()


def test_keep_a_line_from_the_editor(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    from app import transcript_editor as te
    from app.database import Database
    db = Database(str(tmp_path / "e.sqlite3"))
    segs = [{"start": 0.0, "end": 2.0, "text": "Never trust a goat.", "speaker_id": "SPEAKER_00", "speaker_confirmed": True},
            {"start": 2.0, "end": 4.0, "text": "Ha ha ha.", "speaker_id": "SPEAKER_01"}]
    run = {"id": "run1", "recording_id": "rec1", "segments_json": json.dumps(segs), "raw_segments_json": json.dumps(segs),
           "speaker_map_json": json.dumps({"SPEAKER_00": {"player": "Robin", "role": "Player"}}), "metadata_json": "{}",
           "model_name": "test", "device": "cpu", "recording_name": "Probe"}
    ed = te.TranscriptEditor(run, backup_dir=str(tmp_path), name_db=db); ed.show()
    try:
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("in the market", True)))
        ed.table.setCurrentCell(0, 3); ed.mark_quote()
        got = db.quotes("rec1")
        assert len(got) == 1 and got[0]["text"] == "Never trust a goat." and got[0]["speaker_name"] == "Robin"
        assert got[0]["note"] == "in the market" and "· 1" in ed.tool_quotes_btn.text()
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False)))
        ed.table.setCurrentCell(1, 3); ed.mark_quote()
        assert len(db.quotes("rec1")) == 1                      # cancelled: nothing kept
        win = ed.quotes_window(); app.processEvents()
        assert win.kept.rowCount() == 1
    finally:
        ed._discard_unsaved = True; ed.reject()
