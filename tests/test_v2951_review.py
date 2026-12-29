"""v2.95.1: what two reviewers found in v2.92 to v2.95, one test each (made-up data)."""
import json
import time

import pytest
from PySide6.QtWidgets import QMessageBox

from app import backup_folder as bf
from app import ddb_log as d
from app import other_readings as o
from app import people as pp
from app.readings_panel import kept_for
from tests.test_v2911_review import app as qapp, db   # noqa: F401 (fixtures)
from tests.test_v292_windows import nas
from tests.test_v295_prepare_readings import choose, heard, session, wait   # noqa: F401
from test_v266_main_window import app, window   # noqa: F401 (fixtures)


# ---- the backup folder
def test_a_folder_named_backup_is_yours_until_something_proves_otherwise(tmp_path):
    mine = tmp_path / "Backup"; (tmp_path / "Settings").mkdir(); mine.mkdir(); (tmp_path / "Current Transcriptions").mkdir()
    assert bf.one_too_deep(mine) is None
    (tmp_path / "Settings" / "config_2026.json").write_text("{}"); assert bf.one_too_deep(mine) == tmp_path


def test_only_the_program_s_own_files_move_and_one_locked_file_does_not_stop_the_rest(tmp_path, monkeypatch):
    top, inner = nas(tmp_path)
    for p in ("Backup/photos/a.jpg", "Settings/router/mine.cfg", "Backup/localsessionkeeper_2026-01-03_1000.zip.part"):
        (inner / p).parent.mkdir(parents=True, exist_ok=True); (inner / p).write_text("mine")
    (inner / "Backup" / "localsessionkeeper_2026-01-04_1000.zip").write_text("four"); real = bf.Path.rename
    monkeypatch.setattr(bf.Path, "rename", lambda self, t: (_ for _ in ()).throw(PermissionError("open")) if "2026-01-02" in self.name else real(self, t))
    left = bf.move_up(inner)
    assert left == [str(bf.Path(x)) for x in ("Backup/localsessionkeeper_2026-01-02_1000.zip", "Current Transcriptions/C/S2.txt")] and (top / "Settings/config_b.json").exists() and (top / "Backup/localsessionkeeper_2026-01-04_1000.zip").exists()
    assert (inner / "Backup/photos/a.jpg").exists() and (inner / "Settings/router/mine.cfg").exists() and (inner / "Backup/localsessionkeeper_2026-01-03_1000.zip.part").exists()
    with bf._ONE:
        with pytest.raises(OSError, match="at this moment"): bf.move_up(inner)
    assert not bf._ONE.locked()


def test_your_no_is_asked_once(tmp_path, qapp, monkeypatch):   # noqa: F811
    from app import backup_window
    _top, inner = nas(tmp_path); asked = []; monkeypatch.setattr("app.config.save_config", lambda c: True)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(1) or QMessageBox.No)
    cfg = {"backup_folder": str(inner), "backups_dir": str(tmp_path)}; w = backup_window.BackupWindow(cfg, "x", "y"); w.put_right(); w.put_right(); w.folder.editingFinished.emit(); w.daily.toggle()
    assert asked == [1]; w2 = backup_window.BackupWindow(cfg, "x", "y"); w2.put_right(); assert asked == [1]


# ---- Player Assignment
def test_names_changed_in_character_sheets_are_not_undone(db, qapp, monkeypatch):   # noqa: F811
    from app import campaign_dictionary
    from app.people_window import ALSO, CHARACTER, PLAYER, PeopleWindow
    def entry(name, also):
        need = {r[1]: "" for r in db.conn.execute("PRAGMA table_info(campaign_dictionary)") if r[3] and r[4] is None}
        row = {**need, "id": name, "campaign_id": "c", "canonical_name": name, "category": "Character", "also_known_as": also}
        with db.conn: db.conn.execute(f"INSERT INTO campaign_dictionary({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    entry("Thorn", "Thal"); told = []; monkeypatch.setattr(QMessageBox, "information", lambda *a: told.append(a[-1]))
    class Sheets:
        def __init__(self, *a): pass
        def exec(self):
            with db.conn: db.conn.execute("UPDATE campaign_dictionary SET also_known_as='Thal, Lia' WHERE id='Thorn'")
            entry("Newcomer", "Newt")
    monkeypatch.setattr(campaign_dictionary, "CampaignDictionaryDialog", Sheets)
    w = PeopleWindow(db, "c"); w.character_sheets(); r = next(r for r in range(w.table.rowCount()) if w.table.item(r, PLAYER).text() == "Samuel")
    assert w.table.item(r, ALSO).text() == "Thal, Lia" and w.table.cellWidget(r, CHARACTER).findText("Newcomer") >= 0 and w.table.cellWidget(r, CHARACTER).currentText() == "Thorn"
    w.save(); also = lambda: dict(db.conn.execute("SELECT canonical_name, also_known_as FROM campaign_dictionary").fetchall())
    assert also() == {"Thorn": "Thal, Lia", "Newcomer": "Newt"} and not told
    w = PeopleWindow(db, "c"); w.table.item(r, ALSO).setText("Thal"); w.save(); assert also()["Thorn"] == "Thal"   # your own change is kept


from tests.test_v292_windows import played   # noqa: E402


def test_two_characters_with_names_alike_are_two_and_only_players_count():
    m = lambda char, role="Player": {"S": {"player": "Sam", "character": char, "role": role}}
    names = lambda *maps: [x["character"] for x in played(*maps)]
    assert names(m("Marcus"), m("Marcella")) == ["Marcus", "Marcella"] and names(m("The Baron"), m("The Fox")) == ["The Baron", "The Fox"]
    assert names(m("Thal"), m("Thalia Reed")) == ["Thalia Reed"] and names(m("X", "Background"), m("", "DM")) == [""]


# ---- the log
def roll(i, t, total, who, kind="save"):
    return {"id": i, "t": t, "at": 1e9 + t, "total": total, "natural": None, "who": who, "type": kind, "action": "", "name": who, "kind": "", "dice": ""}


def test_a_roll_in_the_list_is_in_the_list_whoever_the_program_took_it_for():
    said = [(1001.0, 17)]
    for row in ({"t": 1001.0, "total": 17, "kind": "save", "who": "Chris"}, {"t": 1001.0, "total": 17, "kind": "check", "who": ""}):
        assert d.compare([roll("a", 1000, 17, "DM")], said, [row])[0]["state"] == "listed"
    both = {r["id"]: r["said_at"] for r in d.compare([roll("a", 1000, 17, "DM"), roll("b", 1010, 17, "Ann")], [], [{"t": 1001.0, "total": 17, "kind": "save", "who": "Ann"}, {"t": 1030.0, "total": 17, "kind": "save", "who": "Bo"}])}
    assert both == {"b": 1001.0, "a": 1030.0}   # the surely right one first


def test_one_row_of_the_list_is_one_anchor():
    log = [roll("a", 0, 5, "Thorn", "damage"), roll("b", 8, 5, "Thorn", "damage")] + [roll(f"x{k}", 900 * k, 20 + k, "Bo") for k in range(1, 7)]
    assert d.place(log, [(3000.0, 5)], 9000, [{"t": 3000.0, "total": 5, "kind": "damage", "who": "Thorn"}]) is None


# ---- whole sessions
def test_ids_given_by_match_voices_are_the_editor_s():
    from app.line_voice import give_ids
    segs = [{"start": 1.0}, {"start": 2.0, "_edit_id": "mine"}, {"start": 3.0}]
    assert give_ids(segs, "run") == 2 and [s["_edit_id"] for s in segs] == [o.line_id("run", 0, {"start": 1.0}), "mine", o.line_id("run", 2, {"start": 3.0})]


def test_a_session_that_fails_is_named_and_the_others_go_on(window, app, heard, monkeypatch):   # noqa: F811
    w, dbw, tmp = window; w.config["whisper_device"] = "cuda"; told = []; monkeypatch.setattr(w, "_notify", told.append); monkeypatch.setattr(QMessageBox, "question", lambda *x, **k: QMessageBox.Yes)
    a, run_a = session(w, dbw, tmp, "one"); b, run_b = session(w, dbw, tmp, "two"); loads = []
    monkeypatch.setattr(o.Reader, "_whisper", lambda self: (None, None) if loads.append(self.args[0]) or self.args[0] == b else (_ for _ in ()).throw(RuntimeError("no memory")))
    choose(w, app, a, b); w.prepare_readings(); wait(w, app)
    assert len(loads) == 2 and len(kept_for(dbw, run_b)) == 30 and not kept_for(dbw, run_a) and "It did not work for one" in told[-1] and "30 lines" in told[-1] and not any("Identify" in t for t in told)
    assert w._readings_run is None


def test_the_session_being_listened_to_is_not_deleted(window, app, heard, monkeypatch):   # noqa: F811
    w, dbw, tmp = window; w.config["whisper_device"] = "cuda"; monkeypatch.setattr(QMessageBox, "question", lambda *x, **k: QMessageBox.Yes); told = []
    for name in ("information", "warning"): monkeypatch.setattr(QMessageBox, name, lambda *x, **k: told.append(x[-1]))
    a, _run = session(w, dbw, tmp, "one", 900); choose(w, app, a); w.prepare_readings(); w.delete_selected_recording()
    assert dbw.get_recording(a) and told; w.diarization_worker.stop(); wait(w, app)


def test_a_save_that_fails_is_told(qapp):   # noqa: F811
    from app.transcript_editor import TranscriptEditor
    class Me:
        logger = None; run = {"id": "r"}; told = []
        class playback_label: setToolTip = staticmethod(lambda t: None)
        def _notify(self, t): self.told.append(t)
    TranscriptEditor._save_failed(Me(), "disk full"); assert "disk full" in Me.told[0]
