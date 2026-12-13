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
    w._queue_paused = False; w._run_starting(); assert w._awake_timer.isActive()
    w._queue_running = False; w._keep_awake_while_busy(); assert not w._awake_timer.isActive()
