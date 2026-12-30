"""v2.149: what D&D Beyond leaves out, one large model at a time, nothing lost (audit group A), and the lines under the one being played. Made-up names."""
import json
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from tests.test_v2122_phone import app, window   # noqa: F401
from tests.test_v21483_recovery import lines, pc, reviewed, texts   # noqa: F401
from tests.test_v284_editor_tools import make   # noqa: F401


# ---------------------------------------------------------------- D&D Beyond
def sheet(custom=True, **more):
    book = {"name": "Thief", "featureName": "Alert", "featureIsFeat": True, "grantedFeats": [{"name": "Alert"}, {"name": "Thief Ability Score Improvements"}]}
    return {"data": dict({"id": 7, "name": "Mira Vale", "inventory": [], "modifiers": {}, "feats": [], "classes": [{"level": 3, "definition": {"name": "Wizard"}}],
                          "stats": [{"id": 2, "value": 16}, {"id": 4, "value": 12}, {"id": 5, "value": 18}],
                          "background": {"hasCustomBackground": custom, "customBackground": {"featuresBackground": book}}}, **more)}


def test_alert_of_a_custom_background_counts():
    from app.ddb_character import summarize
    s = summarize(sheet()); assert s["initiative"] == 5 and "Alert" in s["feats"] and "Alert" in " ".join(s["check_notes"]) and not any("Ability Score" in f for f in s["feats"])
    assert summarize(sheet(custom=False))["initiative"] == 3
    assert summarize(sheet(feats=[{"definition": {"name": "Alert"}}], modifiers={"feat": [{"type": "proficiency", "subType": "initiative"}]}))["initiative"] == 5   # once, not twice


def test_a_bonus_that_names_an_ability_and_what_was_set_by_hand():
    from app.ddb_character import summarize
    s = summarize(sheet(modifiers={"class": [{"type": "bonus", "subType": "arcana", "statId": 5}]},
                        characterValues=[{"typeId": 26, "valueId": "19", "value": 4}, {"typeId": 24, "valueId": "7", "value": 2}, {"typeId": 41, "valueId": "2", "value": 3}, {"typeId": 40, "valueId": "2", "value": 1}, {"typeId": 24, "valueId": None, "value": 9}]))
    assert s["skills"]["Arcana"]["bonus"] == 1 + 4 and s["skills"]["Persuasion"]["level"] == "expertise" and s["skills"]["History"]["bonus"] == 1 + 2
    assert s["saves"]["DEX"]["bonus"] == 3 + 2 + 1


def test_a_sheet_kept_before_gets_it_too():
    from app.ddb_character import summarize, with_background
    old = summarize(sheet()); old.pop("background_feats"); old["initiative"] = 3; old["feats"] = []
    assert with_background(old, sheet(), own=True)["initiative"] == with_background(old, sheet())["initiative"] == 5 and with_background(old, None) is old
    cloak = json.loads(json.dumps(old)); cloak["saves"]["DEX"]["bonus"] = 99   # v2.150: what the newest sheet wears is not put into an earlier session
    assert with_background(cloak, sheet())["saves"]["DEX"]["bonus"] == 99 != with_background(cloak, sheet(), own=True)["saves"]["DEX"]["bonus"]
    other = dict(old, scores=dict(old["scores"], WIS=10)); new = with_background(other, sheet()); assert new["initiative"] == 5 and new["skills"] == other["skills"]   # another sheet: only the feat


# ---------------------------------------------------------------- one large model at a time
class Signal:
    def __init__(self): self.got = []
    def emit(self, *a): self.got.append(a)


def worker(log, name, hold=None):
    from app.local_model import goes_first

    class W:
        progress, failed, _stop = Signal(), Signal(), threading.Event()

        @goes_first
        def run(self):
            log.append(name + " in")
            if hold: hold.wait(5)
            log.append(name + " out")
    return W()


def test_a_second_run_waits_and_can_be_stopped_while_it_waits():
    from app.local_model import card_in_use
    log, hold = [], threading.Event(); a, b, c = worker(log, "a", hold), worker(log, "b"), worker(log, "c")
    ts = [threading.Thread(target=x.run) for x in (a, b, c)]
    ts[0].start()
    while not log: time.sleep(0.01)
    ts[1].start(); c._stop.set(); ts[2].start(); ts[2].join(3); assert not ts[2].is_alive() and c.failed.got == [("Stopped.",)]
    time.sleep(0.3); assert log == ["a in"] and card_in_use() and "Waiting" in b.progress.got[0][0]
    hold.set(); [t.join(3) for t in ts]; assert log == ["a in", "a out", "b in", "b out"] and not card_in_use()


def test_the_main_window_waits_for_an_editor(pc, monkeypatch):   # noqa: F811
    from app import local_model
    began = []; monkeypatch.setattr(pc, "transcribe_selected", lambda *a, **k: began.append(1), raising=False)
    pc.db.add_processing_task(pc.rid, "transcribe"); monkeypatch.setattr(local_model, "_JOBS", [object()])
    pc.start_processing_queue(); assert pc.told[-1][0] == "Busy" and not pc._queue_running
    pc._queue_running = True; pc._start_next_processing_task(); pc._queue_running = False
    assert [t["stage"] for t in pc.db.queued_processing_tasks()] == ["Queued"] and not began


# ---------------------------------------------------------------- A1, A2: deleting
def test_a_campaign_is_deleted_only_with_a_copy_and_the_word(pc, monkeypatch):   # noqa: F811
    before = pc.current_campaign_id; cid = pc.db.create_campaign("Made up", "D&D 5e", ""); monkeypatch.setattr(pc, "current_campaign_id", cid)   # the window is shared by the tests here
    f = Path(pc.config["recordings_dir"]) / "Night 2.wav"; f.write_bytes(b"RIFF"); pc.db.add_recording(cid, str(f)); pc.rid = pc.db.recordings(cid)[0]["id"]; reviewed(pc); said = []; typed = [("no", True)]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: said.append(a[2]) or QMessageBox.Yes); monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: typed[-1])
    pc.delete_campaign(); assert "1 Reviewed line(s)" in said[0] and pc.db.get_campaign(cid) is not None
    typed.append(("DELETE", True)); import app.run_checks as rc; real = rc.copy_db
    monkeypatch.setattr(rc, "copy_db", lambda *a: (_ for _ in ()).throw(OSError("disk"))); pc.delete_campaign(); assert pc.db.get_campaign(cid) is not None and "nothing was deleted" in pc.told[-1][1]
    monkeypatch.setattr(rc, "copy_db", real); pc.delete_campaign(); assert pc.db.get_campaign(cid) is None
    assert pc.db.get_campaign(before) is not None
    copy, = (Path(pc.config["backups_dir"]) / "deleted_campaigns").glob("*.sqlite3"); c = sqlite3.connect(copy)
    assert c.execute("SELECT COUNT(*) FROM transcript_runs").fetchone()[0] >= 1 and c.execute("SELECT COUNT(*) FROM campaigns WHERE id=?", (cid,)).fetchone()[0] == 1; c.close()


def test_a_campaign_with_an_open_editor_is_not_deleted(pc):   # noqa: F811
    import types
    pc._open_editors.append(types.SimpleNamespace(run={"recording_id": pc.rid}))
    try: pc.delete_campaign()
    finally: pc._open_editors.pop()
    assert not pc.asked and pc.db.get_campaign(pc.current_campaign_id) is not None


def test_the_backup_of_a_recording_has_every_table(pc):   # noqa: F811
    run = reviewed(pc); db = pc.db; db.meta_set(f"missed_speech|{run}", "[1]"); db.meta_set("other|x", "no"); db.meta_set(f"level|{pc.rid}", "3")
    db.conn.execute("CREATE TABLE made_later(run_id TEXT, what BLOB)"); db.conn.execute("INSERT INTO made_later VALUES(?,?)", (run, b"\x00\x01")); db.conn.commit()
    out = json.loads(json.dumps(db.export_recording(pc.rid), default=str)); one = out["transcript_runs"][0]
    assert one["settings"] == {f"missed_speech|{run}": "[1]"} and one["made_later"] == [{"run_id": run, "what": {"base64": "AAE="}}] and out["settings"] == {f"level|{pc.rid}": "3"}


# ---------------------------------------------------------------- A3: closing with work that was not applied
def test_the_editor_stays_open_with_a_window_that_does(make):   # noqa: F811
    from PySide6.QtWidgets import QDialog

    class Side(QDialog):
        stay = True

        def closeEvent(self, e): e.ignore() if self.stay else e.accept()
    ed = make(); w = Side(); w.show(); ed._roll_finder = w
    ed.close(); assert ed.isVisible()
    w.stay = False; ed.close(); assert not ed.isVisible(); ed._roll_finder = None


# ---------------------------------------------------------------- A4: text files that cannot be written
def test_a_transcript_without_its_text_files_is_a_finished_one(pc, monkeypatch):   # noqa: F811
    from app.main_window import MainWindow
    reviewed(pc); pc._keep_reviewed = {pc.rid: pc.db.transcript_runs(pc.rid)[0]["id"]}; notes = []; monkeypatch.setattr(MainWindow, "_notify_main", lambda s, t, *a, **k: notes.append(t))
    (Path(pc.config["recordings_dir"]) / "Transcripts").write_text("a file where the folder should be")
    segs = lines("one", "two", "three"); pc.on_transcription_finished(pc.rid, "en", "large", "cpu", "int8", json.dumps({"segments": segs, "text": "one", "metadata": {}}))
    assert texts(pc.db.transcript_runs(pc.rid)[0]) == ["one", "My own words", "three"] and any("could not be written" in n for n in notes)
    assert "fail" not in pc.db.get_recording(pc.rid)["status"].lower()


# ---------------------------------------------------------------- A5: the PC and the phone at once
def test_what_changed_while_the_list_was_open_is_kept():
    from app.missed_speech import together, with_ids
    a, b, c = with_ids([{"start": float(n), "end": n + 1.0, "text": t} for n, t in enumerate("abc")]); new = {"start": 9.0, "end": 10.0, "text": "new"}; base = {a["id"], b["id"], c["id"]}
    assert [h["text"] for h in together(base, [dict(a, text="A"), b], [a, c, new])] == ["A", "new"]   # b was judged on the phone, c in the list
    p = with_ids([dict(a, text="left"), dict(a, text="right")]); assert len({h["id"] for h in p}) == 2 and [h["text"] for h in together(base, p, [a])] == ["left", "right"]
    assert with_ids(with_ids([a, a])) == with_ids([a, a])


def test_the_checked_marks_of_both_are_kept():
    from app.session_list import marks_together
    a, b, c, d = [1.0, 2.0, True], [3.0, 4.0, True], [5.0, 6.0, False], [7.0, 8.0, True]
    assert marks_together([a, b], [a, c], [a, b, d]) == [a, c, d]      # b unticked in the list, c ticked there, d on the phone
    assert marks_together([a, b], [a, b], [a]) == [a]                  # b unticked on the phone


# ---------------------------------------------------------------- A6: "Both"
def test_identify_speakers_does_not_run_after_a_failed_transcription(pc):   # noqa: F811
    db = pc.db; other = db.add_processing_task(pc.rid, "diarize"); db.update_processing_task(other, "Completed")
    t = db.add_processing_task(pc.rid, "transcribe"); d = db.add_processing_task(pc.rid, "diarize"); stage = lambda i: db.conn.execute("SELECT stage,last_error FROM processing_tasks WHERE id=?", (i,)).fetchone()
    assert db.skip_identify_after(d, "x") == 0
    pc._skip_identify(t); assert stage(d)[0] == "Failed" and "did not finish" in stage(d)[1] and stage(other)[0] == "Completed"
    e = db.add_processing_task(pc.rid, "diarize"); t2 = db.add_processing_task(pc.rid, "transcribe") or t; db.conn.execute("UPDATE processing_tasks SET created_at='2000' WHERE id=?", (e,))
    assert db.skip_identify_after(t2, "x") == 0 and stage(e)[0] == "Queued"      # queued before it: it was not waiting for this one


# ---------------------------------------------------------------- playing, and typing
def test_two_lines_stay_in_sight_under_the_one_being_played(make):   # noqa: F811
    from PySide6.QtWidgets import QApplication
    ed = make(); t = ed.table; seen = lambda r: t.visualRect(t.model().index(r, 0)).bottom() <= t.viewport().height() and t.visualRect(t.model().index(r, 0)).top() >= 0
    for r in range(8, 50):
        ed._scroll_with_sound(r); QApplication.processEvents(); assert seen(r), r
        assert seen(r + 2), r
    ed._scroll_with_sound(t.rowCount() - 1); assert seen(t.rowCount() - 1)
