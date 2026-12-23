"""v2.91.1: what two reviewers found in v2.88 to v2.91, one test each (made-up data; Whisper, the NAS and D&D Beyond are played by small functions)."""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import backup_folder as bf
from app import ddb_log as d
from app import local_model
from app import other_readings as o
from app import people as pp
from tests.test_v288_backup_folder import base
from tests.test_v290_other_readings import ed, wait   # noqa: F401 (ed is a fixture)


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def db(tmp_path):
    from app.database import Database
    db = Database(tmp_path / "people.sqlite3")
    maps = [{"S0": {"role": "DM", "player": "Pat"}}, {"S0": {"role": "DM", "player": "Pat"}}, {"S0": {"role": "Player", "player": "Pat"}, "S1": {"role": "Player", "player": "Samuel"}}]
    with db.conn:
        db.conn.execute("INSERT INTO campaigns(id,name,created_at,updated_at) VALUES('c','Test','2026','2026')")
        need = {r[1]: "" for r in db.conn.execute("PRAGMA table_info(transcript_runs)") if r[3] and r[4] is None}
        for n, m in enumerate(maps):
            db.conn.execute("INSERT INTO recordings(id,campaign_id,original_path,filename,imported_at) VALUES(?,'c',?,?,'2026')", (f"r{n}", f"{n}.m4a", f"{n}.m4a"))
            row = {**need, "id": f"t{n}", "recording_id": f"r{n}", "speaker_map_json": json.dumps(m), "segments_json": "[]", "text_content": "", "created_at": "2026"}
            db.conn.execute(f"INSERT INTO transcript_runs({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    db.save_player_characters("c", {"Pat": "Borin", "Samuel": "Thorn"})
    yield db
    db.close()


def test_saving_people_unchanged_keeps_the_character_of_a_guest_dm(db, app):
    from app.people_window import CHARACTER, PLAYER, PeopleWindow
    w = PeopleWindow(db, "c"); w.save(); assert db.player_characters("c") == {"Pat": "Borin", "Samuel": "Thorn"}
    w = PeopleWindow(db, "c"); row = next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == "Samuel")
    w.table.cellWidget(row, CHARACTER).setCurrentText(""); w.save()
    assert db.player_characters("c") == {"Pat": "Borin", "Samuel": ""}   # taken away by hand: that is done


def test_other_names_that_cannot_be_kept_are_told(db, app, monkeypatch):
    from app.people_window import ALSO, PLAYER, PeopleWindow
    told = []; monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[-1]))
    w = PeopleWindow(db, "c"); row = next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == "Samuel")
    w.table.item(row, ALSO).setText("Thorny"); w.save()
    assert told and "Thorn: Thorny" in told[0]


def test_a_new_name_is_not_completed_into_a_known_one(app):
    from PySide6.QtWidgets import QTableWidget, QTableWidgetItem
    from app.people_window import PersonDelegate
    t = QTableWidget(1, 1); t.setItem(0, 0, QTableWidgetItem("")); t.setItemDelegate(PersonDelegate(lambda r: [{"player": "Samuel", "role": "Player", "character": "Thorn"}], t)); t.show()
    t.editItem(t.item(0, 0)); app.processEvents(); box = t.findChild(__import__("PySide6.QtWidgets", fromlist=["QComboBox"]).QComboBox)
    QTest.keyClicks(box.lineEdit(), "Sam"); QTest.keyClick(box.lineEdit(), Qt.Key_Return); app.processEvents()
    assert t.item(0, 0).text() == "Sam"
    t.close()


def test_another_person_brings_their_own_nickname_and_character():
    people = [{"player": "Samuel", "role": "Player", "nicknames": "Sammy", "character": "Thorn", "hidden": False}, {"player": "Robin", "role": "Player", "nicknames": "Rob", "character": "Willow", "hidden": False}]
    was = {"role": "Player", "player_nicknames": "Sammy", "character": "Thorn the old", "include_in_notes": True}
    out = pp.filled(dict(was, player="Robin"), people, people[0]); assert (out["player_nicknames"], out["character"]) == ("Rob", "Willow")
    for name in ("", "Zed"):
        out = pp.filled(dict(was, player=name), people, people[0]); assert (out["player_nicknames"], out["character"], out["role"]) == ("", "", "Player")
    assert pp.filled(dict(was, player="Samuel"), people, people[0]) == dict(was, player="Samuel")


def test_a_backup_never_lands_on_this_pc_when_the_nas_is_gone(tmp_path, app, monkeypatch):
    from app import backup_window
    monkeypatch.chdir(tmp_path); told = []; monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[-1])); monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    path, nas = base(tmp_path), tmp_path / "nas"; nas.mkdir(); here = tmp_path / "backups"; here.mkdir()
    for n in (1, 2):
        (here / f"localsessionkeeper_before_v{n}.sqlite3").write_bytes(b"x")
    w = backup_window.BackupWindow({"backup_folder": str(nas), "backups_dir": str(here)}, path, tmp_path / "config.json")
    nas.rename(tmp_path / "away"); w.back_up_now(); w.move_btn.setEnabled(True); w.move_ticked()
    assert told and not (tmp_path / "Backup").exists() and len(list(here.glob("*.sqlite3"))) == 2
    for bad in ("", "Backup", None):
        with pytest.raises(OSError): bf.back_up(path, bad, tmp_path / "work")
        with pytest.raises(OSError): bf.move_there(here / "localsessionkeeper_before_v1.sqlite3", bad, lambda p: True)


def test_one_locked_text_does_not_spoil_the_backup(tmp_path, monkeypatch):
    path, nas = base(tmp_path), tmp_path / "nas"; nas.mkdir(); bf.back_up(path, nas, tmp_path / "w", now=datetime(2026, 1, 1))
    path = base(tmp_path, "Changed"); real = bf.Path.write_text
    monkeypatch.setattr(bf.Path, "write_text", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("open elsewhere")) if self.name == "Session 1.txt" else real(self, *a, **k))
    done = bf.back_up(path, nas, tmp_path / "w", now=datetime(2026, 1, 2)); assert done["left"] == ["Session 1.txt"] and done["kept"] == 2


def test_two_backups_at_once_say_so(tmp_path):
    path, nas = base(tmp_path), tmp_path / "nas"; nas.mkdir()
    with bf._ONE:
        with pytest.raises(OSError, match="already"): bf.back_up(path, nas, tmp_path / "w")
    assert bf.back_up(path, nas, tmp_path / "w")["kept"] == 1


def roll(i, t, total, natural=None):
    return {"id": i, "t": t, "at": t, "total": total, "natural": natural, "name": i, "action": "", "type": "", "kind": "", "dice": ""}


def test_a_number_said_answers_for_one_roll_of_the_log():
    said = [(100.0, 15)]; ann, bob = roll("Ann", 101, 15), roll("Bob", 108, 20, 15)
    state = lambda listed: {r["id"]: r["state"] for r in d.compare([ann, bob], said, listed)}
    assert state([]) == {"Ann": "said", "Bob": "not said"} and state([{"t": 100.3, "total": 15}]) == {"Ann": "listed", "Bob": "not said"}


def test_a_roll_of_the_log_you_saved_is_not_offered_again():
    from contextlib import nullcontext
    from app.roll_finder_dialog import RollFinderDialog as R
    class Me:
        chosen = []
        def _one_step(self, _t): return nullcontext()
        def _save_roll_now(self, *a): return self.saved
        def _read_back(self, *a): pass
        def _set_choice(self, *a): self.chosen.append(a)
    me = Me(); me.saved = None; R._save_roll(me, {}, {}, None, {"log_key": "ddb|r1|0"}, None, []); assert me.chosen == []
    me.saved = ("key",); R._save_roll(me, {}, {}, None, {"log_key": "ddb|r1|0"}, None, []); assert me.chosen == [("ddb|r1|0", "possible_dismissed", "1")]


def test_ctrl_1_changes_the_line_the_readings_are_shown_for(ed, monkeypatch):
    ed.table.setCurrentCell(5, 3); ed.readings_btn.setChecked(True); wait(lambda: ed.readings.now == ["Line 5 is right"], ed.app)
    monkeypatch.setattr(ed, "_on_heard_line", lambda fn: pytest.fail("acts on the line heard"))
    from PySide6.QtGui import QShortcut
    next(s for s in ed.findChildren(QShortcut) if s.key().toString() == "Ctrl+1").activated.emit()
    assert ed._row_text(5) == "Line 5 is right" and ed._row_text(0) == "Line 0 is wrong"


def test_a_transcript_never_edited_has_the_same_ids_at_every_opening(ed, tmp_path):
    from app.transcript_editor import TranscriptEditor
    first = [ed._row_edit_id(r) for r in range(40)]
    again = TranscriptEditor(ed.run, backup_dir=str(tmp_path), name_db=ed.name_db, campaign_id="c")
    assert [again._row_edit_id(r) for r in range(40)] == first and len(set(first)) == 40
    again._discard_unsaved = True; again.reject()


def test_the_reader_does_not_start_beside_a_recap_or_a_half_typed_time(ed, monkeypatch):
    told = []; monkeypatch.setattr(ed, "_notify", told.append)
    recap = object(); local_model._UP.append(recap)
    try:
        ed.readings_btn.setChecked(True); assert not ed.readings_btn.isChecked() and "recap" in told[-1]
    finally:
        local_model._UP.remove(recap)
    monkeypatch.setattr(ed.readings, "_prepare", lambda: (_ for _ in ()).throw(ValueError("1x")))
    ed.readings_btn.setChecked(True); assert not ed.readings_btn.isChecked() and ed.readings.reader is None and "time" in told[-1] and ed.readings.isHidden()


def test_never_two_whispers_at_once_and_the_program_waits_at_its_end():
    up, most = [], []
    def load():
        up.append(1); most.append(len(up)); time.sleep(0.3); return Model(), None
    class Model:
        def __del__(self): up.pop()
    a, b = (o.Reader("r", "a", "b", load=load, listen=lambda *x: {}) for _ in range(2))
    a.start(); time.sleep(0.05); a.stop(); b.start(); assert b in local_model._UP or not b._ended.wait(1.0)
    o.finish_all(); assert a._ended.is_set() and b._ended.wait(5) and max(most) == 1 and not [m for m in local_model._UP if m in (a, b)]


def test_closing_does_not_hold_the_window(ed):
    ed.table.setCurrentCell(5, 3); gate = threading.Event(); ed.readings._make = lambda *a: o.Reader(*a, load=lambda: (gate.wait(5), None), listen=lambda *x: {})
    ed.readings_btn.setChecked(True); t = time.monotonic(); ed._discard_unsaved = True; ed.reject()
    assert time.monotonic() - t < 1.5 and ed.readings.reader is None and not ed.readings_btn.isChecked(); gate.set(); o.finish_all()
