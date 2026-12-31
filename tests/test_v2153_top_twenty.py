"""v2.153: the points T21 to T30 of docs/TIDY_RULES, each as it went wrong."""
import datetime as real_datetime
import json
import logging
import types
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from app import config as cfg
from app.database import Database
from app.main_window import MainWindow


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "data.sqlite3"))
    yield d
    d.close()


def seg(n, text, who="S1", reviewed=False, at=None):
    a = 10.0 * n if at is None else at
    return {"start": a, "end": a + 4.0, "text": text, "speaker_id": who, "speaker_confirmed": reviewed, "_edit_id": f"id{n}"}


def session(db, tmp, name="Game 1.m4a", camp=None, folder="a"):
    camp = camp or db.create_campaign("Test campaign", "", "")
    (tmp / folder).mkdir(exist_ok=True); f = tmp / folder / name; f.write_bytes(b"x")
    return camp, db.add_recording(camp, f)[1]


def version(db, rid, segs, players=None):
    run = db.save_transcript(rid, "en", "large-v3", " ".join(s["text"] for s in segs), json.dumps(segs))
    db.update_transcript_run(run, " ".join(s["text"] for s in segs), json.dumps(segs), json.dumps(players or {"S1": {"player": "Robin", "role": "Player"}}))
    return run


@pytest.fixture
def window(app, db, tmp_path, monkeypatch):
    c = {**cfg.default_config(), **{k: str(tmp_path / k) for k in ("data_dir", "recordings_dir", "logs_dir", "backups_dir")}}
    for k in ("data_dir", "recordings_dir", "logs_dir", "backups_dir"):
        Path(c[k]).mkdir()
    w = MainWindow(db, c, logging.getLogger("t")); w.told = []
    monkeypatch.setattr(w, "_notify", w.told.append); monkeypatch.setattr(w, "_notify_main", w.told.append)
    yield w
    w.transcription_worker = w.diarization_worker = None; w.close(); w.deleteLater()


# ---- deleting and putting back
def test_a_deleted_version_leaves_a_copy_that_can_be_put_back(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); keep = version(db, rid, [seg(0, "Plain.")]); gone = version(db, rid, [seg(0, "Mine.", reviewed=True)])
    db.set_roll_override(gone, "line:id0|0", "who", "Robin"); db.meta_set(f"talk|{gone}", '{"0.00": "npc"}'); db.save_diarization_turns(gone, [{"start": 0, "end": 4, "speaker_id": "A"}])
    window.refresh_campaigns(camp); window.recording_table.selectRow(0); asked = []
    monkeypatch.setattr("app.main_window.QInputDialog.getItem", lambda *a, **k: (next(x for x in a[3] if gone[:8] in x), True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.Yes)
    monkeypatch.setattr("app.main_window.QInputDialog.getText", lambda *a, **k: ("no", True))
    before = dict(db.run(gone)); window.delete_selected_version()
    assert db.run(gone) is not None and "1 Reviewed" in asked[0] and "1 choice" in asked[0]
    monkeypatch.setattr("app.main_window.QInputDialog.getText", lambda *a, **k: ("DELETE", True)); window.delete_selected_version()
    assert db.run(gone) is None and not db.roll_overrides(gone) and not db.roll_override_times(gone)
    copy = next((tmp_path / "backups_dir" / "deleted_recordings").glob("*version*.json"))
    monkeypatch.setattr("app.main_window.QFileDialog.getOpenFileName", lambda *a, **k: (str(copy), ""))
    window.put_back_deleted()
    assert dict(db.run(gone)) == before and db.roll_overrides(gone) == {("line:id0|0", "who"): "Robin"} and db.diarization_turns(gone) and db.meta_get(f"talk|{gone}")
    with pytest.raises(ValueError, match="already"):
        db.put_back(json.loads(copy.read_text(encoding="utf-8")))
    assert db.run(keep) is not None


def test_a_copy_that_cannot_be_written_deletes_nothing(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "One.")]); version(db, rid, [seg(0, "Two.")])
    window.refresh_campaigns(camp); window.recording_table.selectRow(0); said = []
    monkeypatch.setattr("app.main_window.QInputDialog.getItem", lambda *a, **k: (a[3][0], True)); monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: said.append(a[2])); (tmp_path / "backups_dir" / "deleted_recordings").write_text("a file in the way")
    window.delete_selected_version()
    assert len(db.transcript_runs(rid)) == 2 and "nothing was deleted" in said[0]


def test_a_deleted_recording_comes_back_whole(db, tmp_path):
    camp, rid = session(db, tmp_path); run = version(db, rid, [seg(0, "Before.")]); db.update_transcript_run(run, "Mine.", json.dumps([seg(0, "Mine.", reviewed=True)]), "{}", force_snapshot=True)
    db.set_roll_override(run, "added|1", "added", '{"total": 12}'); db.save_roll_log(run, [{"check": "Attack"}]); db.meta_set(f"recap|{rid}", '{"text": "x"}')
    everything = lambda: {t: sorted(map(repr, map(dict, db.conn.execute(f'SELECT * FROM "{t}"')))) for (t,) in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    before, data = everything(), json.loads(json.dumps(db.export_recording(rid), default=str)); db.delete_recording(rid)
    assert not db.transcript_runs(rid)
    assert db.put_back(data) == {"name": "Game 1.m4a", "versions": 1, "reviewed": 1}
    assert everything() == before
    with pytest.raises(ValueError, match="already"):
        db.put_back(data)
    with pytest.raises(ValueError, match="no copy"):
        db.put_back({"some": "file"})


# ---- a new version of a session you worked on
def test_roll_choices_and_said_as_come_with_the_reviewed_lines(window, db, tmp_path):
    _c, rid = session(db, tmp_path); old_lines = [seg(0, "I roll a 14.", reviewed=True), seg(2, "Not looked at."), seg(4, "And 7 damage.", reviewed=True)]
    old = version(db, rid, old_lines)
    keep = {("line:id0|0", "who"): "Robin", ("ask|line:id0|0", "checked"): "1", ("40.3|damage||0", "check"): "Damage", ("added|1", "added"): '{"total": 9, "start": 20.0}', ("award|luck", "title"): "Lucky"}
    stay = {("line:id2|0", "who"): "Sam", ("line:id0|1", "result_line"): "line:id2|0", ("20.3|save||0", "check"): "CON"}
    for (k, f), v in {**keep, **stay}.items():
        db.set_roll_override(old, k, f, v)
    db.meta_set(f"talk|{old}", json.dumps({"0.00": "npc", "20.00": "chat"}))
    new_lines = [{"start": 0.1, "end": 3.9, "text": "I roll 40."}, {"start": 20.2, "end": 23.0, "text": "Not looked at"}]
    new = db.save_transcript(rid, "en", "large-v3", "x", json.dumps(new_lines))
    assert window._carry_reviewed(rid, new, new_lines, old) == (2, 1)
    assert db.roll_overrides(new) == keep and db.roll_overrides(old) == {**keep, **stay}
    assert json.loads(db.meta_get(f"talk|{new}")) == {"0.00": "npc"}
    assert "5 choice(s)" in window.told[-1] and "1 Said as" in window.told[-1] and "4 belong to lines" in window.told[-1]


def test_the_question_comes_when_the_session_is_queued(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); old = version(db, rid, [seg(0, "Mine.", reviewed=True)]); window.refresh_campaigns(camp); window.recording_table.selectRow(0); asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[1]) or QMessageBox.Cancel); window.queue_selected("both")
    assert asked == ["Keep your Reviewed lines?"] and not db.queued_processing_tasks()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No); window.queue_selected("transcribe")
    assert db.next_processing_task()["keep_reviewed"] == "no"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: pytest.fail("asked again at its turn")); began = []
    monkeypatch.setattr(window, "transcribe_selected", lambda rid=None, keep="": began.append((rid, keep))); window._queue_running = True; window._start_next_processing_task()
    assert began == [(rid, "no")]
    window._answer_keep_reviewed(rid, "no"); assert window._keep_reviewed == {}
    window._answer_keep_reviewed(rid, "yes"); assert window._keep_reviewed == {rid: old}


# ---- the queue
def test_the_queue_leaves_your_campaign_and_row_alone(window, db, tmp_path, monkeypatch):
    mine, _a = session(db, tmp_path); other, rid = session(db, tmp_path, "Other.m4a", db.create_campaign("Other campaign", "", ""), "b")
    db.add_processing_task(rid, "transcribe"); window.refresh_campaigns(mine); began = []
    monkeypatch.setattr(window, "transcribe_selected", lambda rid=None, keep="": began.append(rid))
    window._queue_running = True; window._start_next_processing_task()
    assert began == [rid] and window.current_campaign_id == mine


def test_edit_campaign_changes_the_campaign_it_was_opened_for(window, db, monkeypatch):
    a, b = db.create_campaign("First", "", ""), db.create_campaign("Second", "", ""); window.refresh_campaigns(a)

    class Box:
        def __init__(self, *args): pass
        def exec(self): window.refresh_campaigns(b); return True
        def values(self): return ("First, renamed", "", "")
    monkeypatch.setattr("app.main_window.CampaignDialog", Box); window.edit_campaign()
    assert db.get_campaign(a)["name"] == "First, renamed" and db.get_campaign(b)["name"] == "Second"


def test_stop_now(window, monkeypatch):
    stopped = []; window.transcription_worker = types.SimpleNamespace(stop=lambda: stopped.append(1), paused=False); window._queue_running = True
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No); window.stop_everything_now()
    assert window._queue_running and not stopped                       # No stops nothing
    window._start_queue_when_idle = True
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes); window.stop_everything_now()
    assert stopped and not window._queue_running and not window._start_queue_when_idle


def test_a_close_that_was_held_back_is_forgotten(window):
    window._close_after_stop = True; window._open_editors = [types.SimpleNamespace(close=lambda: None, isVisible=lambda: True)]
    window.close(); window._open_editors = []
    assert not window._close_after_stop


def test_the_daily_backup_is_looked_at_every_hour(window, monkeypatch):
    assert window._backup_timer.isActive() and window._backup_timer.interval() == 3600000


# ---- the settings file
@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "app_root", lambda: tmp_path)
    yield tmp_path / "config.json"
    cfg.fault = ""


def test_a_mistake_in_config_json_is_known_and_never_saved_over(settings, monkeypatch):
    settings.write_text('{"backup_folder": "V:/x",, }', encoding="utf-8"); monkeypatch.undo()
    monkeypatch.setattr(cfg, "app_root", lambda: settings.parent)
    cfg.load_config(); assert cfg.fault
    import importlib.util   # the real save_config: conftest takes it out for every test
    spec = importlib.util.spec_from_file_location("app.config_again", cfg.__file__); own = importlib.util.module_from_spec(spec); spec.loader.exec_module(own)
    own.app_root = lambda: settings.parent; own._program = True; monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    assert own.save_config(own.load_config()) is False and '"V:/x",,' in settings.read_text(encoding="utf-8")
    settings.write_text('{"backup_folder": "V:/x"}', encoding="utf-8-sig")                      # Notepad's mark is no mistake
    c = own.load_config(); assert c["backup_folder"] == "V:/x" and not own.fault and own.save_config(c) is True


# ---- voices and names
def test_a_voice_learned_under_a_wrong_name_goes_when_you_correct_it(window, db, tmp_path):
    camp, rid = session(db, tmp_path); lines = [seg(n, "Words here.", reviewed=True) for n in range(12)]; run = version(db, rid, lines)
    db.save_voice_basis(run, [{"start": s["start"], "end": s["end"], "speaker_id": "A"} for s in lines], {"A": [1.0, 0.0]})
    assert window.update_voiceprints_from_review(run) == 1 and db.has_voiceprints(run)
    for n, s in enumerate(lines):
        s["speaker_id"] = "S1" if n % 2 else "S2"
    db.update_transcript_run(run, "x", json.dumps(lines), json.dumps({"S1": {"player": "Robin", "role": "Player"}, "S2": {"player": "Sam", "role": "Player"}}))
    window.update_voiceprints_from_review(run)
    assert not db.has_voiceprints(run)


def test_somebody_in_two_voice_groups_is_no_rival_of_themselves():
    from app.speaker_recheck import recheck_segments
    segs = [seg(n, "Words.", reviewed=True) for n in range(12)] + [dict(seg(n, "More words.", who=""), speaker_id="") for n in range(12, 20)]
    turns = [{"start": s["start"], "end": s["end"], "speaker_id": "A" if n < 12 else "B"} for n, s in enumerate(segs)]
    done = recheck_segments(segs, turns, {"S1": {"player": "Robin", "role": "Player"}}, {"A": [1.0, 0.05], "B": [1.0, 0.0]},
                            stored_prints=[{"name": "Robin", "role": "Player", "vector": [1.0, 0.0]}, {"name": "Sam", "role": "Player", "vector": [0.0, 1.0]}])
    assert {s["speaker_id"] for s in done[0][12:]} == {"S1"}


def test_never_suggest_wins_over_an_earlier_yes(db):
    camp = db.create_campaign("Test campaign", "", ""); db.record_learned_correction(camp, "Kestral", "Kestrel", True)
    db.record_name_review_decision(camp, "kestral", "Kestrel", False)
    assert not db.campaign_mishearings(camp)
    db.record_name_review_decision(camp, "Kestral", "Kestrel", True); assert len(db.campaign_mishearings(camp)) == 1


# ---- names that are the same
def test_the_same_name_twice():
    from app.file_names import apart
    assert apart(["Game.m4a", "Game.m4a", "Game (2).m4a", "Other"], ending=True) == ["Game.m4a", "Game (2).m4a", "Game (2) (2).m4a", "Other"]


def test_two_recordings_with_the_same_file_name_are_two_sessions(db, tmp_path):
    from app.trends import one_version
    camp, a = session(db, tmp_path); _c, b = session(db, tmp_path, camp=camp, folder="b")
    for rid in (a, b):
        db.save_roll_log(version(db, rid, [seg(0, "x")]), [{"check": "Attack"}])
    assert len(one_version(db.campaign_roll_logs(camp))) == 2


def test_two_sessions_with_the_same_title_are_two_notes(window, db, tmp_path, monkeypatch):
    camp, a = session(db, tmp_path); _c, b = session(db, tmp_path, "Game 2.m4a", camp)
    for rid, words in ((a, "First evening."), (b, "Second evening.")):
        version(db, rid, [seg(0, words, reviewed=True)]); db.set_recording_title(rid, "The mine")
    window.refresh_campaigns(camp); vault = tmp_path / "vault"; vault.mkdir()
    monkeypatch.setattr("app.main_window.QFileDialog.getExistingDirectory", lambda *a, **k: str(vault)); monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(a[2])); window.export_campaign()
    notes = {p.name: p.read_text(encoding="utf-8") for p in vault.rglob("* - transcript.md")}
    assert sorted(notes) == ["The mine (2) - transcript.md", "The mine - transcript.md"]
    assert "First evening." in notes["The mine - transcript.md"] and "Second evening." in notes["The mine (2) - transcript.md"]
    assert len(list(vault.rglob("Sessions/The mine*.md"))) == 2


# ================ found in the second search
from app import obsidian as mw   # noqa: E402
from app import transcript_editor as te   # noqa: E402


@pytest.fixture
def editing(app, db, tmp_path, monkeypatch):
    """(an editor on a stored version, its run id); say(**answers by a word of the title) answers the questions."""
    camp, rid = session(db, tmp_path); made = []
    def go(segs, players=None, draft=None):
        run = version(db, rid, segs, players)
        if draft is not None:
            f = tmp_path / "transcript_drafts" / f"{run}.json"; f.parent.mkdir(exist_ok=True); f.write_text(json.dumps(dict(draft, run_id=run)), encoding="utf-8")
        ed = te.TranscriptEditor(dict(db.run(run)), backup_dir=str(tmp_path), name_db=db, campaign_id=camp); ed.notes = []; monkeypatch.setattr(ed, "_notify", ed.notes.append)
        ed.resize(1200, 800); ed.show(); app.processEvents(); made.append(ed); return ed, run
    go.camp, go.rid = camp, rid
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes); monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    yield go
    for ed in made:
        monkeypatch.setattr(ed, "_force_close", True, raising=False); ed.player.stop(); ed.hide(); ed.deleteLater()


def lines_of(ed):
    return [(s["text"], s["speaker_id"], s["speaker_confirmed"]) for s in ed._read_rows()]


TWO = {"S1": {"player": "Robin", "role": "Player"}, "S2": {"player": "Sam", "role": "Player", "character": "Mira"}}


def test_an_older_draft_says_so_and_no_is_the_default(editing, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append((a[2], a[4])) or a[4])
    new = [seg(0, "Hello there.", who="S2")]; old = {"segments": [seg(0, "Hello there.", who="S1")], "speaker_map": {}, "saved_at": "2020-01-01T10:00:00+00:00"}
    ed, run = editing(new, TWO, draft=old)
    assert "OLDER" in asked[0][0] and asked[0][1] == QMessageBox.No and lines_of(ed)[0][1] == "S2"
    assert [p.name for p in ed.draft_path.parent.glob("*older*")]                                        # kept aside, and no draft any more
    asked.clear(); ed, run = editing(new, TWO, draft={"segments": new, "speaker_map": TWO, "saved_at": "2020-01-01T10:00:00+00:00"})
    assert not asked                                                                                     # the same as saved: nothing to ask
    ed, run = editing(new, TWO, draft=dict(old, saved_at="2090-01-01T10:00:00+00:00"))
    assert asked[0][1] == QMessageBox.Yes and lines_of(ed)[0][1] == "S1"                                 # a newer one: as before


def test_import_and_identify_ask_to_look_at_the_draft_first(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); run = version(db, rid, [seg(0, "x")]); window.refresh_campaigns(camp)
    f = Path(window.config["backups_dir"]) / "transcript_drafts" / f"{run}.json"; f.parent.mkdir(); f.write_text("{}", encoding="utf-8")
    window._queue_active_task_id = 7; window._queue_active_task_failed = False
    monkeypatch.setattr("app.credentials.get_huggingface_token", lambda: pytest.fail("it went on"))
    window.diarize_selected(queued=True, rid=rid)
    assert window._queue_active_task_failed and "not saved" in window._last_task_error
    window._queue_active_task_id = None


def test_split_at_the_cursor_keeps_the_line_and_its_roll_choices(editing, db):
    ed, run = editing([seg(0, "That is a fifteen. Good, next one.")]); ed.table.selectRow(0); ed.table.setCurrentCell(0, 3)
    c = ed._cw(0, 3).textCursor(); c.setPosition(18); ed._cw(0, 3).setTextCursor(c); ed.split_at_cursor()
    now = ed._read_rows()
    assert [s["text"] for s in now] == ["That is a fifteen.", "Good, next one."] and now[0]["_edit_id"] == "id0" and now[1]["_edit_id"] != "id0"
    db.set_roll_override(run, f"line:{now[1]['_edit_id']}|0", "who", "Robin"); ed._merge_row(1)
    assert len(ed._read_rows()) == 1 and "roll finder" in ed.notes[-1]


def merge(ed, monkeypatch):
    picks = iter([ed._speaker_label("S2"), ed._speaker_label("S1")])
    monkeypatch.setattr(te.QInputDialog, "getItem", lambda *a, **k: (next(picks), True)); ed.merge_speakers()


def test_undo_merge_keeps_what_you_corrected_since(editing, monkeypatch):
    ed, _run = editing([seg(0, "One."), seg(1, "Two.", who="S2"), seg(2, "Three.", who="S2")], TWO); merge(ed, monkeypatch)
    assert [x[1] for x in lines_of(ed)] == ["S1"] * 3
    ed._set_row_text(0, "One, corrected."); ed._cw(2, 4).setChecked(True); ed.undo_speaker_merge()
    assert lines_of(ed) == [("One, corrected.", "S1", False), ("Two.", "S2", False), ("Three.", "S2", True)]
    assert ed._values_raw()[2]["S2"]["player"] == "Sam" and ed._values_raw()[2]["S1"]["player"] == "Robin"


def test_ctrl_z_brings_back_who_the_speakers_are(editing, monkeypatch):
    ed, _run = editing([seg(0, "One.", reviewed=True), seg(1, "Two.", who="S2")], TWO); merge(ed, monkeypatch); ed.undo()
    who = ed._values_raw()[2]
    assert lines_of(ed)[1][1] == "S2" and who["S2"]["player"] == "Sam" and who["S2"]["character"] == "Mira" and who["S1"]["player"] == "Robin"
    ed.redo(); assert "S2" not in ed.speaker_map and [x[1] for x in lines_of(ed)] == ["S1", "S1"]
    ed.undo(); asked = []; monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.Yes)
    ed.reset_speaker_assignments(); assert "1 Reviewed" in asked[0] and lines_of(ed)[0] == ("One.", "", False)
    ed.undo(); who = ed._values_raw()[2]
    assert lines_of(ed)[0] == ("One.", "S1", True) and who["S1"]["player"] == "Robin" and who["S2"]["player"] == "Sam"


def test_unknown_speakers_leaves_a_line_you_reviewed_meanwhile(editing):
    from app.review_windows import UnknownSpeakersDialog
    ed, _run = editing([seg(0, "One.", who="S9"), seg(1, "Two.", who="S9"), seg(2, "Three.", who="S9", reviewed=True)], {**TWO, "S9": {}})
    ed.unknown_speakers(); d = ed.findChild(UnknownSpeakersDialog); d._give_all(); d._set("id2", "S1")
    now = ed._read_rows(); now[0].update(speaker_id="S2", speaker_confirmed=True); ed.segments = now; ed._render_segments(); d.accept()
    assert [x[1:] for x in lines_of(ed)] == [("S2", True), (d.bulk_to.currentData(), False), ("S1", True)] and "1 line(s) left" in ed.notes[-1]


def test_review_duplicates_never_takes_the_last_copy(editing):
    from app.review_windows import DuplicateReviewDialog
    ed, _run = editing([seg(0, "The gate is open now.", at=10.0), seg(1, "The gate is open now.", at=11.0), seg(2, "Else.", at=30.0)])
    ed.review_duplicates(); d = ed.findChild(DuplicateReviewDialog); d._rem(0).setCurrentIndex(1)
    ed.segments = [s for s in ed._read_rows() if s["_edit_id"] != "id1"]; ed._render_segments(); d.accept()
    assert [x[0] for x in lines_of(ed)] == ["The gate is open now.", "Else."] and "not removed" in ed.notes[-1]


def test_replace_changes_the_match_you_see(editing):
    ed, _run = editing([seg(0, "cat one cat two cat")]); ed.find_edit.setText("cat"); ed.replace_edit.setText("dog"); ed.table.setCurrentCell(0, 3)
    ed._find_last = (0, 8, 11); ed.replace_current()
    assert lines_of(ed)[0][0] == "cat one dog two cat" and ed._find_last == (0, 16, 19)


def test_retranscribe_does_not_offer_what_you_removed(editing, monkeypatch):
    seen = {}
    class Compare:
        def __init__(self, current, new, *a, ranges=(), **k): seen["ranges"] = ranges; self.slots = []
    monkeypatch.setattr("app.range_dialogs.RangeMergeDialog", Compare)
    ed, _run = editing([seg(0, "Hello.")]); new = [{"start": 10.0, "end": 14.0, "text": "The gate is open now."}, {"start": 15.0, "end": 16.0, "text": "Fine."}]
    ed._remember_removed([new[0]]); ed._range_request = {"start": 8.0, "end": 18.0, "ranges": [(8.0, 18.0)], "padding": 0}
    ed._range_result(json.dumps({"segments": new, "clips": [{"clip_start": 8.0, "segments": new}]}))
    assert [s["text"] for s in seen["ranges"][0][2]] == ["Fine."]


# ---- the roll finder
def test_ctrl_z_in_the_roll_finder_gives_back_the_choice_before(app, monkeypatch):
    import test_v252_rolls as old
    kept, clock = {}, {}; d = old._dialog(kept); tick = iter(range(1, 99))
    def put(k, f, v, when=None):
        (kept.__setitem__((k, f), v), clock.__setitem__((k, f), when or f"2026-01-01T00:00:{next(tick):02d}")) if v else (kept.pop((k, f), None), clock.pop((k, f), None))
    d.ctx.set_override, d.ctx.put_back, d.ctx.override_times = put, put, lambda: dict(clock)
    key = old._save_row(d)["key"]
    for do, field in ((lambda v: d._set_who(key, v), "who"), (lambda v: d._set_field(key, "check", v), "check"), (lambda v: d._set_combat(key, "target", v, ""), "target")):
        do("Wisdom save"); do("Sam"); assert kept[key, field] == "Sam"
        d._undo_choice(); assert kept.get((key, field)) == "Wisdom save", field
    d._undo_choice(); d._undo_choice(); assert set(f for _k, f in kept) == {"who"}
    monkeypatch.setattr("app.roll_finder_dialog.QInputDialog.getInt", lambda *a, **k: (15, True)); d._set_ac("Mira"); assert kept["ac|Mira", "ac"] == "15"
    d._undo_choice(); assert ("ac|Mira", "ac") not in kept and kept[key, "who"] == "Wisdom save"


# ---- notes, names and sessions
def test_a_note_that_cannot_be_written_stays_as_it_was(tmp_path, monkeypatch):
    from app import name_index, obsidian, session_note
    note = tmp_path / "S.md"; session_note.write_session_note(note, 'The "Big" Fight', "Camp", "", {"rolls": "one"})
    assert 'session: "The \\"Big\\" Fight"' in note.read_text(encoding="utf-8")
    names = tmp_path / "N.md"; name_index.write_names_note(names, "Camp", "body"); script = tmp_path / "T.md"
    content = obsidian.write_transcript_note(script, "plain")[0].read_text(encoding="utf-8")
    for f in (note, names):
        f.write_text(f.read_text(encoding="utf-8") + "My own words.", encoding="utf-8")
    for go in (lambda: session_note.write_session_note(note, "S", "Camp", "", {"rolls": "\ud800"}), lambda: name_index.write_names_note(names, "Camp", "\ud800"),
               lambda: obsidian.write_transcript_note(script, "\ud800")):
        with pytest.raises(UnicodeEncodeError):
            go()
    assert "My own words." in note.read_text(encoding="utf-8") and "My own words." in names.read_text(encoding="utf-8") and script.read_text(encoding="utf-8") == content
    assert not list(tmp_path.glob("*.sk-tmp")) and session_note.write_session_note(note, "S", "Camp", "", {"rolls": "two"})[1] == "updated"
    assert "My own words." in note.read_text(encoding="utf-8")


def test_the_backup_folder_shows_the_reviewed_version(db, tmp_path):
    from app.backup_folder import write_texts
    _camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "Checked words.", reviewed=True)]); version(db, rid, [seg(0, "New and unread.")])
    write_texts(db.conn, tmp_path / "nas"); assert "Checked words." in next((tmp_path / "nas").rglob("*.txt")).read_text(encoding="utf-8")


def test_an_earlier_character_stays_with_its_session(app, db, tmp_path):
    from app.session_cast_window import SessionCastWindow
    camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "x")], {"S1": {"player": "Sam", "role": "Player", "character": "Old Tom"}})
    db.save_player_characters(camp, {"Sam": "Mira"})
    people = [{"player": "Sam", "role": "Player", "character": "Mira", "other_characters": "Old Tom", "hidden": False}]
    w = SessionCastWindow(db, camp, people); w.save(); w.deleteLater()
    assert db.player_characters(camp, rid) == {"Sam": "Old Tom"} and db.player_characters(camp) == {"Sam": "Mira"}


def test_the_export_uses_the_character_of_that_session(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "Hello.", reviewed=True)], {"S1": {"player": "Sam", "role": "Player"}})
    db.save_player_characters(camp, {"Sam": "Mira"}); db.save_session_cast({(rid, "Sam"): (True, "Old Tom")}); window.refresh_campaigns(camp); vault = tmp_path / "v"; vault.mkdir()
    monkeypatch.setattr("app.main_window.QFileDialog.getExistingDirectory", lambda *a, **k: str(vault)); monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: pytest.fail(a[2])); seen, real = [], mw.export_session_notes
    monkeypatch.setattr(mw, "export_session_notes", lambda c, items, *a: (seen.extend(i["characters"] for i in items), real(c, items, *a))[1]); window.export_campaign()
    assert seen == [{"Sam": "Old Tom"}]


def test_the_sheet_link_stays_with_the_name(app, db, monkeypatch):
    from app import campaign_dictionary as cd
    camp = db.create_campaign("Test campaign", "", ""); said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2])); monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: said.append(a[2]) or QMessageBox.No)
    d = next(v for v in vars(cd).values() if isinstance(v, type) and hasattr(v, "import_ddb"))(db, camp)
    d._append("Mira", "", "Character"); d._append("Mira Vale", "", "Character")
    monkeypatch.setattr(cd.QInputDialog, "getText", lambda *a, **k: ("https://example.test/1", True))
    monkeypatch.setattr(cd, "fetch_public_character", lambda url: {"name": "Mira", "url": url, "refreshed": "2026-01-02T10:00:00+00:00", "status": "ok"})
    d.import_ddb(); rows = [d._text(r, cd.C_NAME) for r in range(d.table.rowCount())]; assert rows.count("Mira") == 1
    d._merge_rows_into([rows.index("Mira")], rows.index("Mira Vale")); d.save()
    kept = {r["canonical_name"]: r["source_url"] for r in db.campaign_dictionary_entries(camp)}; assert kept == {"Mira Vale": "https://example.test/1"}
    said.clear(); d._append("mira vale", "", "Character"); d.save(); assert "mira vale" in said[0]; d.deleteLater()


# ---- a start that fails, figures, copies
def test_a_program_that_cannot_start_says_so(app, tmp_path, monkeypatch):
    from app import main as m
    c = {**cfg.default_config(), **{k: str(tmp_path / k) for k in ("data_dir", "recordings_dir", "logs_dir", "backups_dir")}}
    for k in ("data_dir", "recordings_dir", "logs_dir", "backups_dir"):
        Path(c[k]).mkdir()
    (tmp_path / "data_dir" / "localsessionkeeper.sqlite3").write_bytes(b"not a database at all" * 200)
    said = []; text = m.could_not_start(ValueError("broken"), "X:/data", c); assert "broken" in text and str(c["backups_dir"]) in text and "README" in text
    monkeypatch.setattr(m, "load_config", lambda: c); monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: said.append(a[2]))
    import sys
    was = sys.excepthook
    try:
        monkeypatch.setattr(m, "QApplication", _Same)
        with pytest.raises(SystemExit) as e:
            m.main()
    finally:
        sys.excepthook = was
    assert e.value.code == 1 and "could not start" in said[0]


class _Same:
    """The QApplication that is there already, for main()."""
    def __new__(cls, *a):
        return QApplication.instance()


def test_not_a_fight_wins_no_award_and_damage_per_hit_counts_what_was_said():
    from app.achievements import achievements
    from app.roll_finder import notable_moments
    from app.stats_more import by_weapon
    hit = dict(kind="damage", character="Mira", role="Player", used="Bow", checked=True)
    rows = [dict(hit, key="a", start=10.0, damage=40, contest=True), dict(hit, key="b", start=90.0, damage=9)]
    won = {a["award"]: a["reason"] for a in achievements(rows)}
    assert won["big_hit"].startswith("9 damage") and won["first_blood"].startswith("9 damage") and not [m for m in notable_moments(rows) if "one go" in m["what"]]
    swing = dict(kind="roll", check_kind="attack", check="Attack roll", character="Mira", role="Player", used="Bow", outcome="pass")
    assert by_weapon([dict(swing, start=t) for t in (1.0, 2.0, 3.0)] + [dict(hit, start=1.5, damage=9)])[0][-1] == 9.0
    assert by_weapon([dict(swing, start=1.0), dict(hit, start=1.5, damage=9), dict(hit, start=1.6, damage=5)])[0][-1] == 14.0


def test_a_copy_that_is_cut_off_leaves_nothing(db, tmp_path, monkeypatch):
    import os
    import sqlite3
    from app import run_checks as rc
    old = tmp_path / "b" / (rc.AUTO_PREFIX + "2020-01-01_1000.part"); old.parent.mkdir(); old.write_bytes(b"x"); os.utime(old, (1, 1)); mine = tmp_path / "b" / "mine.part"; mine.write_bytes(b"y")
    os.utime(mine, (1, 1)); real = sqlite3.connect
    class Bad:
        def __init__(self, c): self.c = c
        def backup(self, _d): raise OSError("the disk went away")
        def close(self): self.c.close()
    monkeypatch.setattr(sqlite3, "connect", lambda p, *a, **k: Bad(real(p, *a, **k)) if "mode=ro" in str(p) else real(p, *a, **k))
    with pytest.raises(OSError, match="went away"):
        rc.copy_before_run(tmp_path / "data.sqlite3", tmp_path / "b")
    assert [p.name for p in (tmp_path / "b").iterdir()] == ["mine.part"]


# ================ found when the changes themselves were looked through
def typed(ed, sid, player):
    r = next(r for r in range(ed.mapping_table.rowCount()) if ed.mapping_table.item(r, 0).text() == sid); ed.mapping_table.item(r, 2).setText(player)


def test_a_name_typed_after_a_merge_or_reset_stays_at_ctrl_z(editing, monkeypatch):
    three = {**TWO, "S3": {"player": "Kim", "role": "Player", "include_in_notes": False}}
    ed, _run = editing([seg(0, "One."), seg(1, "Two.", who="S2"), seg(2, "Three.", who="S3")], three); merge(ed, monkeypatch)
    typed(ed, "S1", "Alex"); r = next(r for r in range(3) if ed.mapping_table.item(r, 0).text() == "S3") if ed.mapping_table.rowCount() > 2 else 1; ed.mapping_table.cellWidget(r, 5).setChecked(True)
    ed._set_row_text(0, "One more."); ed.undo(); who = ed._values_raw()[2]
    assert lines_of(ed)[0][0] == "One." and who["S1"]["player"] == "Alex" and who["S3"]["include_in_notes"]
    ed.undo(); who = ed._values_raw()[2]; assert who["S1"]["player"] == "Alex" and who["S2"]["player"] == "Sam"       # the merge itself: S2 is back, your S1 stays
    ed.reset_speaker_assignments(); ed.speaker_map["S1"] = {"player": "Robin", "role": "Player"}; now = ed._read_rows(); now[0]["speaker_id"] = "S1"
    ed.segments = now; ed._speaker_ids_cache = None; ed._populate_speakers(); ed._render_segments(); ed.undo()
    assert ed._values_raw()[2]["S1"]["player"] == "Robin"


def test_the_parts_of_a_line_split_since_go_back_too(editing, monkeypatch):
    ed, _run = editing([seg(0, "One."), seg(1, "Two words here.", who="S2")], TWO); merge(ed, monkeypatch); ed.table.selectRow(1); ed.table.setCurrentCell(1, 3)
    c = ed._cw(1, 3).textCursor(); c.setPosition(3); ed._cw(1, 3).setTextCursor(c); ed.split_at_cursor(); ed.undo_speaker_merge()
    assert [x[:2] for x in lines_of(ed)] == [("One.", "S1"), ("Two", "S2"), ("words here.", "S2")] and "left as they are" not in ed.notes[-1]


def test_reset_with_a_half_typed_time_says_so(editing, monkeypatch):
    ed, _run = editing([seg(0, "One.", reviewed=True)]); ed._cw(0, 0).setText("00:0x"); said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: said.append(a[2])); monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    ed.reset_speaker_assignments(); assert said and lines_of.__name__ and ed.speaker_map


def test_a_draft_with_only_other_ticks_is_asked_about(editing, monkeypatch):
    asked = []; monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or a[4]); line = seg(0, "One.", reviewed=True)
    ed, _run = editing([line], TWO, draft={"segments": [dict(line, confirmed_voice_sample=True)], "speaker_map": TWO, "saved_at": "2090-01-01T10:00:00+00:00"})
    assert len(asked) == 1 and ed._read_rows()[0]["confirmed_voice_sample"]


def test_review_duplicates_looks_at_every_part(editing):
    from app.dedupe import still_said
    from app.review_windows import DuplicateReviewDialog
    ed, _run = editing([seg(0, "The gate is open now and the guard is asleep by the fire.", at=10.0), seg(1, "The gate is open now", at=10.5), seg(2, "and the guard is asleep by the fire.", at=12.0), seg(3, "Else.", at=30.0)])
    ed.review_duplicates(); d = ed.findChild(DuplicateReviewDialog); d._use_hints(); assert d.removals() == ["id0"]
    ed.segments = [s for s in ed._read_rows() if s["_edit_id"] != "id1"]; ed._render_segments(); d.accept()
    assert "The gate is open now and the guard" in lines_of(ed)[0][0] and "not removed" in ed.notes[-1]
    now = {"a": "Yes we go.", "b": "Yes we go.", "c": "yes, we go"}
    assert still_said({"b": now["b"], "c": now["c"]}, now, {"a", "b"}) and not still_said({"b": now["b"]}, now, {"a", "b"})


def test_the_copy_you_kept_is_offered_again():
    from app.dedupe import fingerprint, without_removed
    gate = lambda t: {"start": t, "end": t + 2, "text": "The gate is open now."}; gone = [fingerprint(gate(10.5))]
    assert without_removed([gate(10.0), gate(10.6), {"start": 13.0, "text": "Fine."}], gone, [gate(10.0)]) == [gate(10.0), {"start": 13.0, "text": "Fine."}]
    assert without_removed([gate(10.0)], gone, []) == []


def test_the_next_task_waits_while_stop_now_asks(window, monkeypatch):
    begun, stopped = [], []; window.transcription_worker = first = types.SimpleNamespace(stop=lambda: stopped.append(1)); window._queue_running = True
    monkeypatch.setattr(window.db, "next_processing_task", lambda: begun.append(1))
    def ask(answer):
        def go(*a, **k):
            window.transcription_worker = None; window._start_next_processing_task(); window._start_queue_when_idle = True; window._start_queue_if_waiting(); assert not begun; return answer
        return go
    monkeypatch.setattr(QMessageBox, "question", ask(QMessageBox.Yes)); window.stop_everything_now(); assert not window._queue_running and not stopped and not begun
    window.transcription_worker = first; window._queue_running = True; monkeypatch.setattr(QMessageBox, "question", ask(QMessageBox.No)); window.stop_everything_now()
    assert window._queue_running; window._start_queue_when_idle = False; QApplication.processEvents(); assert begun


def test_another_answer_about_a_waiting_session_counts(window, db, tmp_path, monkeypatch):
    camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "x", reviewed=True)]); window.refresh_campaigns(camp); window.recording_table.selectRow(0)
    answers = iter([{rid: "yes"}, {rid: "no"}]); monkeypatch.setattr(window, "_ask_before_queueing", lambda ids: next(answers))
    window.queue_selected("transcribe"); window.queue_selected("transcribe"); assert db.next_processing_task()["keep_reviewed"] == "no" and "changed for 1" in window.told[-1]
    monkeypatch.undo(); db.update_processing_task(db.next_processing_task()["id"], "Running")
    monkeypatch.setattr(window, "_which_reviewed", lambda rid: pytest.fail("asked again")); assert window._ask_before_queueing([rid]) == {} and not db.change_keep_reviewed(rid, "yes")


def test_choices_of_the_whole_session_come_along():
    from app.reviewed_carry import carried_choices
    mine = {("ac|Mira", "ac"): "15", ("fight|100", "contest"): "100|200", ("covered|5", "covered"): "9", ("line:gone|0", "who"): "Sam"}
    assert carried_choices(mine, [seg(0, "x")]) == ({k: v for k, v in mine.items() if k[0][:2] in ("ac", "fi")}, 1)


def test_a_wrong_name_in_a_transcript_is_not_made_yours_by_saving(app, db, tmp_path):
    from app.session_cast_window import SessionCastWindow
    camp, rid = session(db, tmp_path); version(db, rid, [seg(0, "x")], {"S1": {"player": "Sam", "role": "Player", "character": "Grimble"}}); db.save_player_characters(camp, {"Sam": "Mira"})
    people = [{"player": "Sam", "role": "Player", "character": "Mira", "other_characters": "", "hidden": False}]
    w = SessionCastWindow(db, camp, people); w.save(); w.deleteLater(); assert not db.session_cast(camp)
    db.save_session_cast({(rid, "Sam"): (True, "Grimble")}); w = SessionCastWindow(db, camp, people); w.save(); w.deleteLater(); assert db.session_cast(camp) == {(rid, "sam"): (True, "Grimble")}


def test_the_same_choice_twice_does_not_take_the_one_before(app):
    import test_v252_rolls as old
    kept, clock = {}, {}; d = old._dialog(kept); tick = iter(range(1, 99))
    def put(k, f, v, when=None):
        (kept.__setitem__((k, f), v), clock.__setitem__((k, f), when or f"2026-01-01T00:00:{next(tick):02d}")) if v else (kept.pop((k, f), None), clock.pop((k, f), None))
    d.ctx.set_override, d.ctx.put_back, d.ctx.override_times = put, put, lambda: dict(clock); key = old._save_row(d)["key"]
    for name in ("Sam", "Robin", "Robin"):
        d._set_who(key, name)
    d._undo_choice(); assert kept[key, "who"] == "Sam"
    head = {"folder_vs": "", "member_keys": [key]}; d._set_folder_target(head, "Goblin")
    d._set_folder_target({**head, "folder_vs": "Goblin"}, "Ogre"); was = kept.get((key, "target")); d._undo_choice(); assert was == "Ogre" and kept[key, "target"] == "Goblin"


def test_a_note_keeps_its_date_and_can_be_written_while_it_is_open(tmp_path, monkeypatch):
    import os
    import time
    from app import file_names as fn
    note = tmp_path / ("n" * 180 + ".md"); note.write_text("old", encoding="utf-8"); made = note.stat().st_ctime; time.sleep(1.2); fn.write_whole(note, "new")
    assert note.read_text(encoding="utf-8") == "new" and (os.name != "nt" or abs(note.stat().st_ctime - made) < 0.1)
    monkeypatch.setattr(fn.time, "sleep", lambda s: None)
    monkeypatch.setattr(fn.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("open"))); fn.write_whole(note, "newer")
    assert note.read_text(encoding="utf-8") == "newer" and [p.name for p in tmp_path.iterdir()] == [note.name]


def test_a_new_speaker_does_not_get_the_number_of_one_that_may_come_back(editing, monkeypatch):
    who = {"SPEAKER_01": {"player": "Robin", "role": "Player"}, "SPEAKER_02": {"player": "Sam", "role": "Player"}}
    ed, _run = editing([seg(0, "One.", who="SPEAKER_01"), seg(1, "Two.", who="SPEAKER_02")], who); picks = iter([ed._speaker_label("SPEAKER_02"), ed._speaker_label("SPEAKER_01")])
    monkeypatch.setattr(te.QInputDialog, "getItem", lambda *a, **k: (next(picks), True)); ed.merge_speakers(); assert ed.set_speaker_person("", {"player": "Kim"}) == "SPEAKER_03"
    ed.speaker_map["SPEAKER_02"] = {"player": "Alex", "role": "Player"}; ed._populate_speakers(); ed.undo_speaker_merge(); got = ed._values_raw()[2]   # and when it was given all the same
    assert lines_of(ed)[1][1] == "SPEAKER_04" and got["SPEAKER_04"]["player"] == "Sam" and got["SPEAKER_02"]["player"] == "Alex" and got["SPEAKER_03"]["player"] == "Kim"
    ed.reset_speaker_assignments(); ed.speaker_map["SPEAKER_01"] = {"role": "Unknown", "player": ""}; ed._populate_speakers(); ed.undo(); assert ed._values_raw()[2]["SPEAKER_01"]["player"] == "Robin"


def test_undo_merge_twice_and_a_part_you_named(editing, monkeypatch):
    ed, _run = editing([seg(0, "One."), seg(1, "Two words here now.", who="S2")], TWO); merge(ed, monkeypatch)
    ed._apply_markup_rows([("id1", [(None, "Two words"), ("Robin", "here now.")], [None, "S1"])]); ed.undo_speaker_merge()
    assert [x[1:] for x in lines_of(ed)] == [("S1", False), ("S2", False), ("S1", True)]
    ed.undo(); merge_state = lines_of(ed); ed._speaker_merge_undo = None; ed.undo_speaker_merge(); assert lines_of(ed) == merge_state


def test_your_corrected_copy_is_no_reason_to_lose_the_words():
    from app.dedupe import fingerprint, without_removed
    heard = [{"start": 10.0, "end": 12.0, "text": "The gate is open now."}, {"start": 13.4, "end": 15.0, "text": "Fine then."}]; gone = [fingerprint({"start": 10.5, "text": "The gate is open now."})]
    assert without_removed(heard, gone, [{"start": 10.0, "end": 12.5, "text": "The gate is open now, Mira."}]) == heard and without_removed(heard, gone, []) == heard[1:]


def test_the_queue_starts_again_after_a_failed_write(window, db, monkeypatch):
    real = db.update_processing_task; window._queue_running = True; window._queue_active_task_id = "x"
    monkeypatch.setattr(db, "update_processing_task", lambda *a: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        window._finish_queued_task()
    assert window._queue_active_task_id is None
    monkeypatch.setattr(db, "update_processing_task", real); window._queue_running, window._queue_active_task_id, begun = False, "left", []
    monkeypatch.setattr(db, "next_processing_task", lambda: begun.append(1)); window.start_processing_queue(); assert begun


def test_your_roll_for_a_wrong_one_does_not_stand_beside_it():
    from app.reviewed_carry import carried_choices
    mine = {("added|1", "added"): json.dumps({"total": 13, "instead_of": "line:gone|0"}), ("added|2", "added"): json.dumps({"total": 9, "instead_of": "line:id0|0"}), ("added|3", "added"): '{"total": 5}'}
    got, left = carried_choices(mine, [seg(0, "x")]); assert sorted(k for k, _f in got) == ["added|2", "added|3"] and left == 1
