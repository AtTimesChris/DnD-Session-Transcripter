"""v2.92: one Save & close, an icon per window, Player Assignment with sheet, sessions and voice, a wrongly chosen backup folder put right (made-up data)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from app import backup_folder as bf
from app import people as pp
from tests.test_v2911_review import app, db   # noqa: F401 (fixtures)
from tests.test_v290_other_readings import ed   # noqa: F401 (fixture)


def nas(tmp_path):
    top = tmp_path / "Editor"; inner = top / "Backup"
    for p, text in (("Backup/localsessionkeeper_2026-01-01_1000.zip", "one"), ("Settings/config_a.json", "{}"), ("Current Transcriptions/C/S1.txt", bf.TEXT_MARK + " old"), ("Current Transcriptions/C/S2.txt", "my own"),
                    ("Backup/Backup/localsessionkeeper_2026-01-02_1000.zip", "two"), ("Backup/Settings/config_a.json", "{}"), ("Backup/Settings/config_b.json", "{1}"),
                    ("Backup/Current Transcriptions/C/S1.txt", bf.TEXT_MARK + " new"), ("Backup/Current Transcriptions/C/S2.txt", bf.TEXT_MARK + " x")):
        (top / p).parent.mkdir(parents=True, exist_ok=True); (top / p).write_text(text, encoding="utf-8")
    os.utime(top / "Current Transcriptions/C/S1.txt", (1, 1))
    return top, inner


def test_the_folder_inside_the_folder(tmp_path):
    top, inner = nas(tmp_path)
    assert bf.one_too_deep(inner) == top and bf.one_too_deep(top) is None and bf.one_too_deep(tmp_path) is None
    other = tmp_path / "x" / "Backup"; other.mkdir(parents=True); assert bf.one_too_deep(other) is None   # a folder of that name with nothing of ours around it
    assert bf.move_up(inner) == [str(bf.Path("Current Transcriptions/C/S2.txt"))]
    assert len(bf.backups(top)) == 2 and sorted(p.name for p in (top / "Settings").iterdir()) == ["config_a.json", "config_b.json"]
    text = lambda n: (top / "Current Transcriptions" / "C" / n).read_text(encoding="utf-8")
    assert text("S1.txt").endswith("new") and text("S2.txt") == "my own" and not (inner / "Backup").exists() and not (inner / "Settings").exists()


def test_the_window_puts_it_right_on_your_yes_and_does_one_job_at_a_time(tmp_path, app, monkeypatch):
    from app import backup_window
    top, inner = nas(tmp_path); saved = []; monkeypatch.setattr("app.config.save_config", lambda c: saved.append(dict(c))); monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    cfg = {"backup_folder": str(inner), "backups_dir": str(tmp_path)}
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No); w = backup_window.BackupWindow(cfg, "x", "y"); w.put_right(); assert cfg["backup_folder"] == str(inner) and (inner / "Backup").exists()
    cfg["backup_folder_as_is"] = ""   # v2.95.1: a No is remembered for that folder
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes); w.put_right()
    assert bf.Path(cfg["backup_folder"]) == top and saved and "2 backup(s) there" in w.there.text()
    seen = []; monkeypatch.setattr(backup_window, "run_blocking_in_thread", lambda *a, **k: seen.append((w.now_btn.isEnabled(), w.move_btn.isEnabled(), w.browse_btn.isEnabled())) or {"file": "f", "size": 1, "texts": 0, "left": [], "removed": []})
    w.back_up_now(); assert seen == [(False, False, False)] and w.now_btn.isEnabled() and w.browse_btn.isEnabled()


def test_one_button_closes_the_editor_and_the_sound_only_speaks_up_when_needed(ed):
    texts = [b.text() for b in ed.findChildren(QPushButton)]
    assert texts.count("Save && close") == 1 and "Close" not in texts and ed.close_btn.isVisibleTo(ed)
    note = ed.playback_label
    for text, shown in (("Listening: Levelled · ready", False), ("No sound output · check Windows sound settings", True), ("Playing selected segment from its start…", False), ("Preparing louder audio…", True)):
        note.setText(text); assert note.isVisibleTo(ed) == shown and note.text() == text
    ed._set_row_text(3, "Changed"); ed._schedule_draft_save(); ed.close_btn.click(); assert not ed.isVisible()


def test_every_working_window_has_its_own_icon(app):
    import importlib
    from app import icon
    for module, name in (("transcript_editor", "TranscriptEditor"), ("roll_finder_dialog", "RollFinderDialog"), ("roll_finder_dialog", "PossibleRollsDialog"), ("name_review_dialog", "NameReviewDialog"), ("points_window", "PointsDialog"),
                         ("recap_window", "RecapDialog"), ("quotes_window", "QuotesDialog"), ("people_window", "PeopleWindow"), ("search_window", "TranscriptSearchDialog"), ("backup_window", "BackupWindow")):
        assert hasattr(importlib.import_module("app." + module), name) and not icon.window_icon(name).pixmap(32, 32).isNull()
    assert set(icon.KINDS) >= {"TranscriptEditor", "BackupWindow"} and icon.window_icon("Other") is None


def played(*maps, now="", other=""):
    from types import SimpleNamespace
    db = SimpleNamespace(sessions_played=lambda c: [{"id": n, "title": str(n), "day": "", "maps": [m]} for n, m in enumerate(maps)], session_cast=lambda c: {})
    return pp.played(*pp.attendance(db, "c", [{"player": "Sam", "role": "Player", "character": now, "other_characters": other, "hidden": False}]), "Sam")


def test_which_character_in_which_session():
    m = lambda who, char: {"S1": {"player": who, "character": char, "role": "Player"}}
    got = played(m("Sam", "Thal"), m("sam", "Thalia Reed"), m("Sam", "Brakk"), m("Sam", ""), m("Robin", "Thalia"))
    assert [(x["character"], [t for t, _d in x["sessions"]]) for x in got] == [("Thalia Reed", ["0", "1"]), ("Brakk", ["2"]), ("", ["3", "4"])]   # v2.135: a player is in every session
    assert pp.sheet_line({"classes": "Rogue 3", "race": "Halfling", "hp_max": 22, "ac_estimate": 16, "passive": {"perception": 13}, "spells": [1, 2]}) == "Rogue 3, Halfling · 22 hit points · AC about 16 · passive Perception 13 · 2 spells"
    assert pp.sheet_line({}) == "" == pp.sheet_line(None)


def test_player_assignment_tells_about_the_selected_player(db, app):
    from app.people_window import PLAYER, PeopleWindow
    with db.conn:
        db.conn.execute("INSERT INTO speaker_voiceprints(id,campaign_id,run_id,person,role,vector_json,seconds,created_at) VALUES('v','c','t2','Samuel','Player','[]',120,'2026')")
    w = PeopleWindow(db, "c", "Test"); assert w.windowTitle() == "Player Assignment · Test"
    row = lambda name: next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == name)
    w.table.selectRow(row("Samuel")); text = w.about.text()
    assert "Plays Thorn" in text and "no D&amp;D Beyond sheet is linked yet" in text and "1 voice sample(s) of Samuel" in text
    w._read_voices(); w.table.selectRow(row("Pat")); assert "not learned yet" in w.about.text() and "3 of 3 session(s)" in w.about.text()
