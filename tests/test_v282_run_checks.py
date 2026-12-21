"""v2.82 (N152, N155): Windows kept awake during a run, and a note when the disk is nearly full."""
from types import SimpleNamespace

from app.run_checks import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, KeepAwake, space_note
from test_v266_main_window import app, window   # noqa: F401  (fixtures)

GB = 1024 ** 3


def test_asked_once_and_given_back():
    calls = []
    k = KeepAwake(calls.append)
    assert [k.update(b) for b in (False, True, True, False, False)] == [False, True, False, True, False]
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED, ES_CONTINUOUS]


def test_a_refusal_by_windows_is_harmless():
    def broken(flags):
        raise OSError
    k = KeepAwake(broken)
    assert not k.update(True) and not k.on


def test_note_only_when_space_is_low(tmp_path):
    def free(gb):
        return lambda p: SimpleNamespace(free=gb * GB)
    assert space_note([tmp_path], free(50)) == ""
    note = space_note([tmp_path, tmp_path / "not" / "made yet"], free(1.5))
    assert note.count("1.5 GB free") == 1   # the same drive once

    def gone(p):
        raise OSError
    assert space_note([tmp_path], gone) == ""


def test_the_main_window_follows_the_queue(window):
    w, _db, _tmp = window
    calls = []
    w._awake = KeepAwake(calls.append)
    w._keep_awake_while_busy(); assert calls == []
    w._queue_running = True; w._keep_awake_while_busy(); assert w._awake.on
    w._queue_paused = True; w._keep_awake_while_busy(); assert not w._awake.on   # paused: the PC may sleep
    assert not w._awake_timer.isActive()   # idle: no timer running
    w.config["backups_dir"] = str(_tmp / "backups")   # never the real backups folder
    w._queue_paused = False; w._run_starting(); assert w._awake_timer.isActive()
    w._queue_running = False; w._keep_awake_while_busy(); assert not w._awake_timer.isActive()


def test_quick_check_reads_only(tmp_path):
    import sqlite3
    from app.run_checks import quick_check
    p = tmp_path / "probe.sqlite3"
    c = sqlite3.connect(p); c.execute("create table t(x)"); c.execute("insert into t values (1)"); c.commit(); c.close()
    before = p.stat().st_mtime_ns
    assert quick_check(p) == "ok" and p.stat().st_mtime_ns == before
    p.write_bytes(b"SQLite format 3\0" + b"\xff" * 4000)
    try:
        answer = quick_check(p)
    except sqlite3.DatabaseError:
        answer = "error"
    assert answer != "ok"


def test_a_problem_is_noted(window, monkeypatch):
    w, _db, _tmp = window
    said = []
    monkeypatch.setattr(w, "_notify_main", said.append)
    w._database_checked("ok"); assert said == []
    w._database_checked("row 7 missing from index"); assert "row 7 missing" in said[0]


def test_the_check_runs_at_start_and_reports(window, app):
    from PySide6.QtTest import QTest
    w, _db, _tmp = window
    seen = []
    w._database_checked = seen.append
    w._check_database()
    for _ in range(40):
        if seen:
            break
        QTest.qWait(100)
    assert seen == ["ok"]


def test_a_copy_before_a_new_version(tmp_path):
    import sqlite3
    from app.run_checks import copy_before_new_version
    db = tmp_path / "data" / "db.sqlite3"; db.parent.mkdir()
    c = sqlite3.connect(db); c.execute("pragma journal_mode=wal"); c.execute("create table t(x)"); c.execute("insert into t values (7)"); c.commit()
    marker, backups = tmp_path / "data" / "last_version.txt", tmp_path / "backups"
    kept, note = copy_before_new_version(db, backups, "9.9", marker)   # the row is still in the WAL: the copy has it
    c.close()
    assert kept.name == "localsessionkeeper_before_v9.9.sqlite3" and "kept" in note
    k = sqlite3.connect(kept); assert k.execute("select x from t").fetchone() == (7,); k.close()
    assert copy_before_new_version(db, backups, "9.9", marker) == (None, "")   # once per version
    assert len(list(backups.iterdir())) == 1


def test_no_room_means_no_copy_and_a_note(tmp_path):
    from app.run_checks import copy_before_new_version
    db = tmp_path / "db.sqlite3"; db.write_bytes(b"x" * 100)
    kept, note = copy_before_new_version(db, tmp_path / "b", "9.9", tmp_path / "m.txt", usage=lambda p: SimpleNamespace(free=10))
    assert kept is None and "not enough disk space" in note and not (tmp_path / "m.txt").exists()   # tried again next start


def test_a_new_install_makes_no_copy(tmp_path):
    from app.run_checks import copy_before_new_version
    assert copy_before_new_version(tmp_path / "none.sqlite3", tmp_path / "b", "9.9", tmp_path / "m.txt") == (None, "")
    assert (tmp_path / "m.txt").read_text() == "9.9"


def test_a_copy_before_a_run_keeps_the_newest_three(tmp_path):
    import os
    import sqlite3
    from app.run_checks import copy_before_run
    db = tmp_path / "db.sqlite3"; c = sqlite3.connect(db); c.execute("create table t(x)"); c.commit(); c.close()
    b = tmp_path / "backups"; b.mkdir(); (b / "mine.zip").write_text("x"); (b / "localsessionkeeper_before_v9.sqlite3").write_text("x")
    t0 = 1_800_000_000
    made = []
    for day in range(5):
        out, removed = copy_before_run(db, b, now=t0 + day * 86400)
        made.append(out)
    left = sorted(p.name for p in b.iterdir())
    assert [p.name for p in made[-3:]] == [n for n in left if n.startswith("localsessionkeeper_auto_")]
    assert "mine.zip" in left and "localsessionkeeper_before_v9.sqlite3" in left   # nothing else is touched
    assert copy_before_run(db, b, now=t0 + 4 * 86400 + 3600) == (None, [])   # within 12 hours: no second copy


def test_a_test_never_copies_into_the_real_backups(tmp_path):
    from pathlib import Path
    from app import run_checks
    db = tmp_path / "t.sqlite3"; db.write_bytes(b"x")
    real = Path(__file__).resolve().parents[1] / "backups"
    # a day far ahead: without the guard in conftest it would be due
    assert run_checks.copy_before_run(db, real, now=4102444800) == (None, [])
