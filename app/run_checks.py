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


def copy_before_new_version(db_path, backups_dir, version, marker_path, usage=shutil.disk_usage):
    """v2.82 (N153): the first start of a new version keeps a copy of the database before it can change any tables.
    SQLite's own backup from a read-only connection (a consistent copy, the WAL included). Old copies are never deleted
    here. -> (copy path or None, note for the yellow bar or '')."""
    import sqlite3
    db_path, marker = Path(db_path), Path(marker_path)
    try:
        seen = marker.read_text(encoding="utf-8").strip()
    except OSError:
        seen = ""
    if seen == version:
        return None, ""
    if not db_path.is_file():   # a new install: nothing to keep
        marker.parent.mkdir(parents=True, exist_ok=True); marker.write_text(version, encoding="utf-8")
        return None, ""
    out = Path(backups_dir) / f"localsessionkeeper_before_v{version}.sqlite3"
    out.parent.mkdir(parents=True, exist_ok=True)
    size = db_path.stat().st_size
    if usage(str(out.parent)).free < 2 * size + LOW_SPACE:
        return None, (f"No database copy was kept before v{version}: not enough disk space. "
                      "Free some space; the copy is tried again at the next start.")
    if out.exists():
        out = out.with_name(out.stem + "_2" + out.suffix)
    tmp = out.with_suffix(".part")
    src = sqlite3.connect("file:" + db_path.absolute().as_posix() + "?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")   # one file on its own, like any copy
    finally:
        dst.close(); src.close()
    tmp.replace(out)
    marker.write_text(version, encoding="utf-8")
    return out, f"A copy of the database from before v{version} was kept: {out.name} in the backups folder (delete it when happy)."
