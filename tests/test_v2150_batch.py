"""v2.150: hits on the party in What happened, falls on a repeated number everywhere, one initiative order, saves that fail are said, the reason of the
right task, Player Assignment from the roll finder, the backup by the watcher, and busy windows that say what and how long. Made-up names only."""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from test_v263_manual import DM, _dialog, seg


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def row(kind, t, **k):
    return {"kind": kind, "key": f"{kind}|{t}", "start": float(t), "check_kind": k.pop("check", ""), "check": "", "character": "", "player": "", "role": "Player", "vs": "", "effect": "",
            "total": None, "nat": None, "damage": None, "outcome": "", **k}


# ---- group B ---------------------------------------------------------------------------------------------------------
def test_what_happened_lists_the_hits_on_the_party():
    from app.session_points import _from_rolls
    rows = [row("taken", 100, amount=18, target="Mira Vale", vs="Grik"), row("dm_damage", 200, damage=21, character="Tov", role="", npc="Ogre"),
            row("dm_damage", 210, damage=21, character="Tov", role="", twice=True), row("taken", 300, amount=9, target="Grik")]
    texts = [p["text"] for p in _from_rolls(rows, 0, ["Mira", "Tov"])]
    assert texts == ["Mira takes 18 damage from Grik.", "Tov takes 21 damage from Ogre."]


FIGHT = [row("roll", 10, check="initiative", character="Mira", total=15), row("roll", 20, check="attack", character="Mira", total=17, outcome="pass"), row("damage", 24, damage=9, character="Mira", check="damage"),
         row("dm_attack", 40, check="attack", character="Tov", role="", total=19), row("dm_damage", 44, damage=12, character="Tov", role="")]


def test_a_fall_on_a_number_said_again_counts_everywhere():
    from app.death_saves import death_saves
    from app.events import events_markdown
    from app.fight_log import fight_details
    from app.session_points import _from_rolls
    from app.stats_more import fights
    rows = FIGHT + [row("roll_repeat", 43, character="Tov", effect="down", total=19), row("damage_repeat", 30, damage=9, character="Mira", vs="Grik", effect="killed"),
                    row("roll", 70, check="death", character="Tov", total=12, outcome="pass")]
    assert [f["downs"] for f in fights(rows)] == [1] and len(fight_details(rows, party=["Mira", "Tov"])[0]["falls"]) == 1
    saves = death_saves(rows); assert [(s["who"], s["marked"], s["successes"]) for s in saves] == [("Tov", True, 1)]
    texts = [p["text"] for p in _from_rolls(rows, 0, ["Mira", "Tov"])]
    assert "Tov goes down." in texts and "Mira kills Grik." in texts
    assert "1 kill(s) · 1 down" in events_markdown([{"title": "The bridge", "start": 0, "end": 100}], roll_rows=rows)
    assert fights(rows)[0]["damage_dealt"] == 9   # the number itself still counts once


def test_the_fights_tab_shows_the_roll_finders_order(app):
    from app.fight_log import initiative
    ini = lambda t, who, total, place, of: row("roll", t, check="initiative", character=who, total=total, place=place, order_of=of)
    rows = [ini(5, "Tov", 3, 0, 1), ini(100, "Mira", 12, 1, 2), ini(101, "Tov", 12, 0, 2), ini(102, "Bo", 8, 2, 2)]
    assert initiative(rows, 90, 400, ["Mira", "Tov", "Eve"]) == ([("Tov", 12), ("Mira", 12), ("Bo", 8)], ["Eve"])
    d = _dialog([seg(10, DM, "Roll initiative."), seg(14, "s1", "Eleven."), seg(18, "s2", "Seventeen.")], {})
    kept = [r for r in d.log_rows() if r.get("check_kind") == "initiative" and r["total"]]
    assert kept and all(r["order_of"] == 1 for r in kept)
    assert initiative(kept, 10, 60, [])[0] == [("Tov", 17), ("Mira", 11)]
    d.close()


def test_a_save_that_fails_is_said_once(app, monkeypatch, caplog):
    from app import notices
    said = []; monkeypatch.setattr(notices, "notify", lambda text, *a, **k: said.append(text))
    d = _dialog([seg(10, DM, "Give me a stealth check."), seg(14, "s1", "Fifteen.")], {})

    def broken(rows):
        raise OSError("the disk is full")
    d.ctx.save_log = broken; d._save_log(); d._save_log()
    assert len(said) == 1 and "the disk is full" in said[0] and "could not be saved" in caplog.text
    d.ctx.save_log = lambda rows: None; d._save_log(); d.ctx.save_log = broken; d._save_log()
    assert len(said) == 2   # it worked in between: a new fault is said again
    d.close()


def test_player_assignment_opens_from_the_roll_finder(app):
    asked = []; d = _dialog([seg(10, DM, "Give me a stealth check."), seg(14, "s1", "Fifteen.")], {})
    d.ctx.edit_players = lambda: asked.append("players") or True
    acts = {a.text(): a for a in d.more_menu.actions()}; assert "Players and characters…" not in acts
    acts["Player Assignment…"].trigger(); assert asked == ["players"]; d.close()


@pytest.fixture
def main(app, tmp_path):
    import copy
    import logging
    from app import theme
    from app.config import load_config
    from app.database import Database
    from app.main_window import MainWindow
    cfg = copy.deepcopy(load_config()); theme.configure(cfg); cfg["data_dir"] = str(tmp_path); cfg["backups_dir"] = str(tmp_path / "backups")
    db = Database(str(tmp_path / "localsessionkeeper.sqlite3")); one, two = db.create_campaign("One"), db.create_campaign("Two")
    w = MainWindow(db, cfg, logging.getLogger("probe")); yield w, db, one, two, tmp_path
    w.close(); db.conn.close()


def test_player_assignment_is_for_the_editors_campaign(main, monkeypatch):
    from app import people_window
    w, db, one, two, _tmp = main; seen = []

    class Window:
        def __init__(self, _db, campaign, name, parent, player=""):
            seen.append((campaign, name))

        def exec(self):
            return 1
    monkeypatch.setattr(people_window, "PeopleWindow", Window); w.current_campaign_id = one
    assert w.manage_people(campaign_id=two) is True and w.manage_people() is True and seen == [(two, "Two"), (one, "One")]


def test_a_failed_task_shows_its_own_reason(main, monkeypatch):
    w, db, *_ = main; told = []
    monkeypatch.setattr(w, "_finish_queued_task", lambda failed=False, error="": told.append((failed, error)))
    monkeypatch.setattr(w, "refresh_jobs", lambda: None)
    w._queue_active_task_id = "t1"; w._last_task_error = ""; w.on_transcription_failed("r", "CUDA out of memory"); w.on_transcription_thread_finished()
    w._last_task_error = ""   # as _start_next_processing_task does
    w._diarization_last_error = True; w._voice_follow = None; w.on_diarization_thread_finished()
    assert told[0][0] and "memory" in told[0][1] and told[1] == (True, "Speaker identification failed"); w._queue_active_task_id = None


# ---- the backup by the watcher ---------------------------------------------------------------------------------------
@pytest.fixture
def home(tmp_path):
    """A program folder as on the PC: config.json, data with a database in WAL mode, and a backup folder elsewhere."""
    root, nas = tmp_path / "program", tmp_path / "nas"; (root / "data").mkdir(parents=True); nas.mkdir()
    db = root / "data" / "localsessionkeeper.sqlite3"; c = sqlite3.connect(db); c.execute("PRAGMA journal_mode=WAL")
    c.executescript("CREATE TABLE recordings(id, filename, campaign_id); CREATE TABLE campaigns(id, name); CREATE TABLE transcript_runs(recording_id, segments_json, speaker_map_json, created_at)")
    c.execute("INSERT INTO campaigns VALUES('c','Probe')"); c.commit(); c.close()
    (root / "config.json").write_text(json.dumps({"backup_folder": str(nas), "backup_folder_daily": True, "data_dir": "data", "backups_dir": "backups"}), encoding="utf-8")
    return root, nas, db


def _older(db, **ago):
    t = (datetime.now() - timedelta(**ago)).timestamp(); os.utime(db, (t, t))


def test_the_watcher_backs_up_what_no_backup_has(home):
    from app import backup_folder as bf
    from app.watch_backup import Keeper, report
    root, nas, db = home; state = {"open": True}; clock = {"now": datetime.now()}
    k = Keeper(root, "pipe", open_now=lambda pipe: state["open"], now=lambda: clock["now"])
    _older(db, hours=1); before = db.read_bytes()
    assert k.look() == "" and not bf.backups(nas)          # the program is open
    state["open"] = False; made = k.look()
    assert made and len(bf.backups(nas)) == 1 and report(root / "data")["file"] == Path(made).name and db.read_bytes() == before
    clock["now"] += timedelta(hours=9); assert k.look() == ""   # nothing changed since (only reading it leaves an empty -wal)
    c = sqlite3.connect(db); c.execute("INSERT INTO campaigns VALUES('d','Work of the evening')"); c.commit(); c.close()
    clock["now"] = datetime.now() + timedelta(minutes=1); assert k.look() == ""   # just written, and a backup was made a moment ago
    _older(db, minutes=-60); clock["now"] = datetime.now() + timedelta(hours=2); assert k.look() == ""       # not yet three hours apart
    clock["now"] = datetime.now() + timedelta(hours=4); assert k.look() and len(bf.backups(nas)) == 2


def test_the_watcher_waits_for_the_nas_and_listens_to_your_choice(home, caplog):
    from app import backup_folder as bf
    from app.watch_backup import Keeper, report
    root, nas, db = home; _older(db, hours=1); k = Keeper(root, "pipe", open_now=lambda pipe: False); cfg = json.loads((root / "config.json").read_text())
    put = lambda **new: (root / "config.json").write_text(json.dumps({**cfg, **new}), encoding="utf-8")
    put(backup_folder=str(nas) + "_off"); caplog.set_level("INFO", "localsessionkeeper"); assert k.look() == k.look() == ""
    assert caplog.text.count("cannot be reached") == 1 and "cannot be reached" in report(root / "data")["failed"]
    put(backup_folder_daily=False); assert k.look() == "" and not bf.backups(nas)
    put(); assert k.look() and "failed" not in report(root / "data")


def test_two_programs_never_back_up_at_once(home):
    from app import backup_folder as bf
    root, nas, db = home; work = root / "backups"
    other = subprocess.Popen([sys.executable, "-c", "import os,sys\nfrom app import backup_folder as bf\nwith bf._turn(sys.argv[1]):\n    print('in', flush=True); sys.stdin.read(); os._exit(1)", str(work)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=str(Path(bf.__file__).parents[1]))
    try:
        assert other.stdout.readline().strip() == b"in"
        with pytest.raises(bf.Busy):
            bf.back_up(db, nas, work)
    finally:
        other.stdin.close(); other.wait(20)   # it ends without giving the lock back, as when Windows stops it
    assert bf.back_up(db, nas, work)["file"]   # Windows gave the lock back


def test_open_is_only_looked_at(app):
    from app.watch_backup import is_open
    from PySide6.QtNetwork import QLocalServer
    name = f"LSK-test-{os.getpid()}"; s = QLocalServer(); called = []; s.newConnection.connect(lambda: called.append(1))
    assert not is_open(name) and is_open("") and s.listen(name) and is_open(name)
    app.processEvents(); assert not called; s.close(); assert not is_open(name)


def test_an_empty_database_is_not_todays_backup(tmp_path):
    from app import backup_folder as bf
    place = tmp_path / "Backup"; place.mkdir(); now = datetime(2026, 12, 28, 12, 0)
    (place / "localsessionkeeper_2026-12-27_0100.zip").write_bytes(b"x" * 6_000_000); (place / "localsessionkeeper_2026-12-28_0454.zip").write_bytes(b"x" * 8000)
    assert bf.due(tmp_path, now) and [p.name for p in bf.blank_ones(tmp_path)] == ["localsessionkeeper_2026-12-28_0454.zip"] and len(bf.backups(tmp_path)) == 1


def test_several_a_day_do_not_push_out_the_days_before():
    from app import backup_folder as bf
    now = datetime(2026, 12, 30, 23, 0); times = [now - timedelta(days=d, hours=h) for d in range(10) for h in (0, 4, 8)]
    keep = bf.to_keep(times, now); assert {t.date() for t in times if t >= now - timedelta(days=7)} <= {t.date() for t in keep}


def test_a_test_window_makes_no_backup(main):
    w, db, _one, _two, tmp = main; w.config["backup_folder"] = str(tmp / "nas"); (tmp / "nas").mkdir()
    w._daily_backup(); time.sleep(0.5); assert not list((tmp / "nas").rglob("*")) and not [t for t in threading.enumerate() if t.name == "daily backup"]


# ---- busy windows ----------------------------------------------------------------------------------------------------
def test_how_much_is_done_is_read_from_the_text():
    from app.busy import fraction, length
    assert fraction("Listening to line 26 of 101…") == pytest.approx(0.2475, abs=1e-3) and fraction("Version 2 of 4 (B)… piece 6 of 10") == pytest.approx(0.375)
    assert fraction("Listening to piece 3 of 4… 50%") == pytest.approx(0.625) and fraction("Loading Whisper large-v3…") is None
    assert fraction("step 2 of 4: checking the copy") is None and fraction("1 of 1: book.pdf") is None and fraction("step 2 of 4: packing copy 6 of 11") == pytest.approx(5 / 11)
    assert [length(s) for s in (0.2, 42, 65, 125, 1500, 7300)] == ["1 s", "42 s", "1 min 5 s", "2 min 5 s", "25 min", "2 h 1 min"]


def test_time_left_from_the_count_or_from_the_last_time(tmp_path):
    from app import busy
    busy.remember_in(tmp_path / "t.json"); now = [0.0]
    try:
        p = busy.Pace(clock=lambda: now[0]); p.say("Loading the voice model…"); now[0] = 12; assert p.line() == (None, "Busy for 12 s")
        p.say("Listening to line 1 of 100…"); now[0] = 22; p.say("Listening to line 26 of 100…")
        assert p.line() == (25, "Busy for 22 s · about 30 s left"); p.end()
        busy.remember_in(tmp_path / "t.json")   # the next start of the program
        p = busy.Pace(clock=lambda: now[0]); p.say("Loading the voice model…"); assert p.line()[1] == "Busy for 1 s · this step usually takes 12 s"
        now[0] += 40; assert p.line()[1].endswith("longer this time"); p.end(finished=False); assert busy.usual("Loading the voice model…") == 12   # stopped: not counted
        p = busy.Pace(clock=lambda: now[0]); p.say("Transcribing · about 3:00 remaining", 40.0); assert p.line() == (40, "Busy for 1 s")
    finally:
        busy._file = None; busy._times.clear()


def test_the_busy_window_shows_what_and_how_long(app):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QWidget
    from app.background import WorkBar, run_blocking_in_thread, step
    seen, parent = [], QWidget()
    look = QTimer(); look.setInterval(100); look.timeout.connect(lambda: seen.extend((d.labelText(), d.maximum(), d.value()) for d in app.topLevelWidgets() if isinstance(d, WorkBar) and d.isVisible())); look.start()

    def work():
        for n in range(1, 6):
            step(f"{n} of 5: book {n}"); time.sleep(0.25)
        return "done"
    assert run_blocking_in_thread(work, parent=parent, label="Reading 5 books…") == "done"; look.stop()
    assert any(t.startswith("Reading 5 books…\n4 of 5: book 4\nBusy for ") and top == 100 and at == 60 for t, top, at in seen)
    step("outside a run: nothing happens")


def test_stop_is_only_said_by_you(app):
    from PySide6.QtWidgets import QPushButton
    from app.background import WorkBar
    stopped = []; bar = WorkBar("Test", None, "Working…"); bar.canceled.connect(lambda: stopped.append(1)); bar.show(); bar.end(); assert not stopped
    bar = WorkBar("Test", None, "Working…"); bar.canceled.connect(lambda: stopped.append(1)); bar.show(); bar.findChild(QPushButton).click(); assert stopped == [1]; bar.end()


def test_no_busy_window_of_its_own():
    """Every busy window is the one that says how long: nothing else in the program makes a progress window or only turns the pointer into a clock."""
    root = Path(__file__).resolve().parents[1] / "app"
    assert [p.name for p in root.glob("*.py") if ("QProgressDialog(" in p.read_text(encoding="utf-8") or "WaitCursor" in p.read_text(encoding="utf-8"))] == ["background.py"]


# ---- found by the review of this version, before it went out -----------------------------------------------------------
def test_a_small_new_database_is_not_backed_up_at_every_look(home):
    from app import backup_folder as bf
    from app.watch_backup import Keeper
    root, nas, db = home; _older(db, hours=1); (nas / "Backup").mkdir(); (nas / "Backup" / "localsessionkeeper_2026-01-01_0100.zip").write_bytes(b"x" * 6_000_000)
    clock = {"now": datetime.now()}; k = Keeper(root, "pipe", open_now=lambda pipe: False, now=lambda: clock["now"]); made = []
    for _n in range(40):
        made.append(k.look()); clock["now"] += timedelta(minutes=10)
    assert len([m for m in made if m]) == 1 and not bf.due(nas, db_path=db)


def test_a_nas_that_is_off_is_only_a_fault_when_there_is_work(home):
    from app.watch_backup import Keeper, report
    root, nas, db = home; _older(db, hours=1); state = {"open": False}; k = Keeper(root, "pipe", open_now=lambda pipe: state["open"]); assert k.look()
    away = nas.with_name("nas_off"); nas.rename(away); assert k.look() == "" and "failed" not in report(root / "data")      # all of it is backed up
    _older(db, minutes=-60); k.now = lambda: datetime.now() + timedelta(hours=5); k.look(); first = report(root / "data"); assert "cannot be reached" in first["failed"]
    k.now = lambda: datetime.now() + timedelta(hours=6); k.look(); assert report(root / "data") == first                    # the same evening: said once
    state["open"] = True; k.look(); state["open"] = False; k.look(); assert report(root / "data")["at"] != first["at"]     # the next evening: said again
    away.rename(nas); _older(db, hours=1); k.look(); assert "failed" not in report(root / "data")                         # nothing is missing any more


def test_stop_keeps_the_busy_window_away(app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from app.background import WorkBar
    bar = WorkBar("Test", None, "Working…"); bar.show(); bar.say("Listening to piece 3 of 40… 35%"); bar.findChild(QPushButton).click()
    assert not bar.isVisible(); QTest.qWait(1300); bar.say("Listening to piece 4 of 40… 35%"); assert not bar.isVisible(); bar.end()


def test_a_note_is_not_shown_for_what_is_quick_and_waits_for_a_question(app):
    from PySide6.QtWidgets import QApplication, QProgressDialog
    from app import busy
    from app.background import asking, saying
    up = lambda: [d for d in QApplication.topLevelWidgets() if isinstance(d, QProgressDialog) and d.isVisible()]; busy._times.pop("quick", None); seen = []
    for _n in range(3):
        with saying("Counting…", key="quick"):
            seen.append(len(up())); time.sleep(0.02)
    assert seen == [1, 0, 0]
    busy._times.pop("asks", None)
    with saying("Opening…", key="asks"):
        assert up() and QApplication.overrideCursor()
        with asking():
            assert not up() and QApplication.overrideCursor() is None
        assert up() and QApplication.overrideCursor()
    assert not up() and QApplication.overrideCursor() is None and busy.usual("asks") is None   # the time of a question is not the time of the work


def test_two_latecomers_are_in_the_fights_order():
    from app.fight_log import initiative
    ini = lambda t, who, total, place, of: row("roll", t, check="initiative", character=who, total=total, place=place, order_of=of)
    rows = [ini(100, "Mira", 20, 0, 1), ini(101, "Tov", 15, 1, 1), ini(102, "Bo", 9, 2, 1), ini(600, "Eve", 12, 0, 2), ini(601, "Mira", 3, 1, 2)]
    assert initiative(rows, 90, 900, ["Mira", "Tov", "Bo", "Eve"]) == ([("Mira", 20), ("Tov", 15), ("Eve", 12), ("Bo", 9)], [])


def test_the_half_the_phone_did_not_judge_stays():
    from app.missed_speech import split_parts, together, with_ids
    h = with_ids([{"start": 1.0, "end": 3.0, "text": "one two", "group": "", "words": []}])[0]; base = {h["id"]}
    parts = split_parts(h, [("one", "s1"), ("two", "s2")]); stored = together(base, parts, [h]); base |= {x["id"] for x in parts}
    assert [x["text"] for x in stored] == ["one", "two"]
    assert [x["text"] for x in together(base, parts[1:], stored[1:])] == ["two"]   # the phone took "one" off, then the PC did


def test_a_correction_further_away_keeps_waiting(app):
    lines = [seg(10, "s1", "Early words."), seg(60, DM, "Give me a stealth check."), seg(64, "s1", "Fifteen.")]
    d = _dialog(lines, {}); d.table.setCurrentCell(next(i for i, x in enumerate(d.shown) if x["type"] == "roll"), 0); d._show_context(d.table.currentRow())
    assert len(d.ctx_lines) == 2; d._ctx_before += 90; d._show_context(d.table.currentRow(), keep=True); assert len(d.ctx_lines) == 3
    d.ctx_table.item(0, 2).setText("Other words."); eid = d.ctx_lines[0]["_edit_id"]; assert d._edits == {eid: "Other words."}
    d._rebuild(); assert d._edits == {eid: "Other words."} and d.apply_btn.isEnabled() and d.ctx_table.item(0, 2).text() == "Other words."; d._edits = {}; d.close()


def test_paused_stays_on_the_screen(main):
    from PySide6.QtTest import QTest
    w, *_ = main

    class Worker:
        paused = stopping = False

        def pause(self):
            self.paused = True

        def resume(self):
            self.paused = False
    w.transcription_worker = Worker(); w._task_time("Loading Whisper…"); assert "Busy for" in w.progress_label.text()
    w.toggle_transcription_pause(); QTest.qWait(1300); w._task_time("Transcribing · 1m / 30m"); assert w.progress_label.text().startswith("Paused")
    w.toggle_transcription_pause(); w._task_time("Transcribing · 1m / 30m"); assert w.progress_label.text().startswith("Transcribing"); w.transcription_worker = None
