"""v2.82: small safeguards around long runs (Qt-free): Windows is kept awake while one is going (N155), and a note when
the disk is nearly full (N152)."""
import shutil
from pathlib import Path

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
LOW_SPACE = 5 * 1024 ** 3   # a prepared WAV is about 0.1 GB an hour; the database grows with each kept version


def _windows(flags):
    import ctypes
    call = ctypes.windll.kernel32.SetThreadExecutionState
    call.argtypes, call.restype = [ctypes.c_uint], ctypes.c_uint
    return call(flags)


class KeepAwake:
    """Asks Windows not to sleep while busy. Only the ordinary "a program is working" request: the screen may still turn
    off, no power setting is changed, and Windows drops it by itself when the program ends. Always from one thread."""

    def __init__(self, call=_windows):
        self._call, self.on = call, False

    def update(self, busy):
        """-> True when it changed."""
        busy = bool(busy)
        if busy == self.on:
            return False
        try:
            self._call(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if busy else 0))
        except Exception:
            return False
        self.on = busy
        return True


def space_note(folders, usage=shutil.disk_usage, low=LOW_SPACE):
    """'' or a note naming each drive with little room left (each drive once)."""
    seen, out = set(), []
    for folder in folders:
        p = Path(folder).absolute()
        while not p.exists() and p != p.parent:
            p = p.parent
        if p.anchor in seen:
            continue
        seen.add(p.anchor)
        try:
            free = usage(str(p)).free
        except OSError:
            continue
        if free < low:
            out.append(f"{p.anchor} has {free / 1024 ** 3:.1f} GB free")
    return ("Little disk space left: " + ", ".join(out) + ". A run may stop part-way. Queue → Free disk space… can help.") if out else ""


def quick_check(db_path):
    """v2.82 (N148): SQLite's own quick check, on a read-only connection of its own (nothing is written).
    -> 'ok', or what SQLite reports (first 5 lines)."""
    import sqlite3
    uri = "file:" + Path(db_path).absolute().as_posix() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=30)
    try:
        rows = [str(r[0]) for r in conn.execute("PRAGMA quick_check").fetchmany(5)]
    finally:
        conn.close()
    return "ok" if rows == ["ok"] else "; ".join(rows) or "no answer"
