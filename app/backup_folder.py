"""v2.88: backups in a folder of your choice, for instance on a NAS (File → Backup folder…). Qt-free.

    Backup\\localsessionkeeper_2026-12-22_1745.zip     the whole database, checked after writing, each one complete on its own
    Settings\\config_2026-12-22_1745.json              the settings, when they changed
    Current Transcriptions\\<campaign>\\<session>.txt   the most Reviewed transcript of every session, to read without the program

Each backup stands alone on purpose: with only the differences kept, one bad file would spoil every later backup.
How long they stay: the newest 7, the last one of each of the past 7 days and 8 weeks, and the last one of every month for good. The rule only
ever touches files with this program's own backup name; copies moved here from this PC, and anything else in the folder, stay."""
import contextlib
import hashlib
import json
import re
import shutil
import sqlite3
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from . import came_out
from .file_names import clean as safe_name
from .run_checks import copy_db
from .transcript_search import speaker_name
from .clock import clock as _clock

BACKUP, SETTINGS, TEXTS = "Backup", "Settings", "Current Transcriptions"
KEEP_NEWEST, KEEP_DAYS, KEEP_WEEKS = 7, 7, 8
APART, QUIET = timedelta(hours=3), timedelta(minutes=5)   # the watcher: time between two backups, and since the last change to the database
RULE = (f"Kept there: the newest {KEEP_NEWEST} backups, the last one of each of the past {KEEP_DAYS} days and {KEEP_WEEKS} weeks, and the last one of every month "
        "for good. Older ones in between are removed. Nothing else in the folder is ever removed.")
TEXT_MARK = "Local SessionKeeper · current transcript"
_OURS = re.compile(r"localsessionkeeper_(\d{4}-\d\d-\d\d_\d{4})\.zip")
_INNER = "localsessionkeeper.sqlite3"


def made_at(path):
    """When this backup was made, from its name; None for every file that is not one of the regular backups."""
    m = _OURS.fullmatch(Path(path).name)
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d_%H%M") if m else None
    except ValueError:
        return None


def backups(folder):
    """[(time, path)] of the regular backups, newest first."""
    return sorted(((t, p) for t, p, _size in _all(folder) if not _blank(_size, folder)), reverse=True)


def _all(folder):
    return [(made_at(p), p, p.stat().st_size) for p in (Path(folder) / BACKUP).glob("localsessionkeeper_*.zip") if made_at(p)]


def _blank(size, folder):
    """v2.150: a backup of an empty database (a test window on the real settings made three in Dec 2026) says nothing about yours: it is not
    "today's backup", takes no place in the rule, and is left for you to delete."""
    return size < 100_000 and max((s for _t, _p, s in _all(folder)), default=0) > 5_000_000


def blank_ones(folder):
    return sorted(p for _t, p, size in _all(folder) if _blank(size, folder))


def to_keep(times, now):
    """Which of these times stay (see RULE)."""
    times = sorted(set(times), reverse=True)
    keep, days, weeks, months = set(times[:KEEP_NEWEST]), set(), set(), set()
    for t in times:
        if t.date() not in days and t >= now - timedelta(days=KEEP_DAYS):
            keep.add(t)
        days.add(t.date())
        week, month = tuple(t.isocalendar())[:2], (t.year, t.month)
        if week not in weeks and t >= now - timedelta(weeks=KEEP_WEEKS):
            keep.add(t)
        if month not in months:
            keep.add(t)
        weeks.add(week); months.add(month)
    return keep


def _last(db_path, folder):
    """The newest backup that counts, as a list of one or none. Of a database that is small itself (a new start with the same folder) a small one counts."""
    small = db_path is not None and Path(db_path).stat().st_size < 5_000_000
    return sorted(((t, p) for t, p, _size in _all(folder)), reverse=True)[:1] if small else backups(folder)[:1]


def due(folder, now=None, db_path=None):
    """True when no backup was made today."""
    last = _last(db_path, folder)
    return not last or last[0][0].date() < (now or datetime.now()).date()


def changed_at(db_path):
    """When something was last written to the database (its -wal file holds the newest part; an empty one is made by only reading)."""
    return datetime.fromtimestamp(max(p.stat().st_mtime for p in (Path(db_path), Path(f"{db_path}-wal")) if p.is_file() and p.stat().st_size))


def behind(db_path, folder):
    """True when something was written after the newest backup."""
    last = _last(db_path, folder)
    return not last or last[0][0] + timedelta(minutes=1) < changed_at(db_path)


def wanted(db_path, folder, now=None):
    """v2.150, for the watcher, with the program closed: True when there is work that no backup has yet. The program's own daily one is made at its
    start, so that evening's work is not in it."""
    now = now or datetime.now()
    newest = max((t for t, _p, _size in _all(folder)), default=None)   # of any size: whatever is wrong, never one at every look
    return now - changed_at(db_path) >= QUIET and (newest is None or now - newest >= APART) and behind(db_path, folder)


def _digest(stream):
    h = hashlib.sha256()
    while block := stream.read(1 << 20):
        h.update(block)
    return h.hexdigest()


def zip_checked(source, target, inner=None):
    """Pack one file as target (.zip) and read it back whole: only a zip whose content is the same gets the name. Never replaces a file."""
    source, target = Path(source), Path(target)
    if target.exists():
        raise FileExistsError(f"There is already a file {target.name}.")
    inner, part = inner or source.name, target.with_name(target.name + ".part")
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(source, inner)
        with open(source, "rb") as f:
            want = _digest(f)
        with zipfile.ZipFile(part) as z, z.open(inner) as f:
            if _digest(f) != want:
                raise OSError(f"{target.name} did not come out the same in {target.parent}.")
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return target




def transcript_text(session, segments, speaker_map, made):
    """The transcript as plain text: time, who, words; ✓ for Reviewed."""
    done = sum(1 for s in segments if s.get("speaker_confirmed"))
    lines = [f"{TEXT_MARK} · {session} · {len(segments)} lines, {done} Reviewed (✓) · version of {made}", ""]
    for s in segments:
        who = speaker_name(s.get("speaker_id"), speaker_map) or "?"
        lines.append(f"{_clock(s.get('start'))} {'✓' if s.get('speaker_confirmed') else ' '} {who}: {' '.join(str(s.get('text') or '').split())}")
    return "\n".join(lines) + "\n"


def write_texts(conn, folder):
    """The most Reviewed transcript of every session, written only where it changed. -> (written, [names left alone])."""
    written, left, used = 0, [], set()
    rows = conn.execute("SELECT r.id, r.filename, c.name FROM recordings r JOIN campaigns c ON c.id=r.campaign_id ORDER BY c.name, r.filename, r.id").fetchall()
    for rid, filename, campaign in rows:
        run = conn.execute("SELECT segments_json, speaker_map_json, created_at FROM transcript_runs WHERE recording_id=? "
                           "ORDER BY COALESCE(reviewed_count,0) DESC, created_at DESC, rowid DESC LIMIT 1", (rid,)).fetchone()   # as Database.best_run
        if not run:
            continue
        session = Path(filename or "").stem
        place = Path(folder) / TEXTS / safe_name(campaign)
        path, n = place / f"{safe_name(session)}.txt", 2
        while str(path).lower() in used:   # two recordings with one name
            path, n = place / f"{safe_name(session)} ({n}).txt", n + 1
        used.add(str(path).lower())
        text = transcript_text(session, json.loads(run[0] or "[]"), json.loads(run[1] or "{}"), str(run[2] or "")[:10])
        try:
            if path.exists():
                now = path.read_text(encoding="utf-8", errors="replace")
                if now == text:
                    continue
                if not now.startswith(TEXT_MARK):   # a file of the user's own with that name
                    left.append(path.name); continue
            place.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n"); written += 1
        except OSError:   # open in a program that locks it: the others and the backup itself go on
            left.append(path.name)
    return written, left


def copy_settings(config_path, folder, stamp):
    """The settings, when they differ from the newest copy there."""
    config_path, place = Path(config_path), Path(folder) / SETTINGS
    if not config_path.is_file():
        return None
    data, old = config_path.read_bytes(), sorted(place.glob("config_*.json"))
    if old and old[-1].read_bytes() == data:
        return None
    place.mkdir(parents=True, exist_ok=True)
    out = place / f"config_{stamp}.json"
    out.write_bytes(data)
    return out


def _whole(folder):
    """A folder without its drive ("", "Backup") would quietly be one on this PC."""
    if not str(folder or "").strip() or not Path(folder).is_absolute():
        raise OSError("No backup folder is chosen.")
    return Path(folder)


_ONE = threading.Lock()


class Busy(OSError):
    """A backup is being made already, here or by the watcher."""


@contextlib.contextmanager
def _turn(work_dir):
    """v2.150: never two at once, also not in two programs (the watcher is one of its own). Windows gives the lock back when a program ends."""
    busy = Busy("A backup is being made already. Try again in a few minutes.")
    if not _ONE.acquire(blocking=False):
        raise busy
    try:
        Path(work_dir).mkdir(parents=True, exist_ok=True)
        with open(Path(work_dir) / "_for_the_backup_folder.lock", "a+b") as f:
            f.seek(0)
            try:
                _lock(f, True)
            except OSError:
                raise busy from None
            try:
                yield
            finally:
                f.seek(0); _lock(f, False)
    finally:
        with contextlib.suppress(OSError):   # another program has it: its turn
            (Path(work_dir) / "_for_the_backup_folder.lock").unlink(missing_ok=True)
        _ONE.release()


def _lock(f, on):
    try:
        import msvcrt
    except ImportError:   # not Windows: only the lock inside this program
        return
    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK if on else msvcrt.LK_UNLCK, 1)


def back_up(db_path, folder, work_dir, *args, **kwargs):
    """One backup now (_back_up); never two at once: the daily one, Back up now and the watcher use the same work file."""
    with _turn(work_dir):
        return _back_up(db_path, folder, work_dir, *args, **kwargs)


def _held(conn):
    """How much of your work a database holds."""
    one = lambda sql: int(conn.execute(sql).fetchone()[0] or 0)
    return {"sessions": one("SELECT COUNT(*) FROM recordings"), "versions": one("SELECT COUNT(*) FROM transcript_runs"),
            "reviewed": one("SELECT SUM(MAX(0, COALESCE(reviewed_count, 0))) FROM transcript_runs"), "roll_choices": one("SELECT COUNT(*) FROM roll_overrides")}


def _holds(db_path):
    """The same of the program's own database, only read. None when it cannot be told."""
    try:
        with contextlib.closing(sqlite3.connect(Path(db_path).absolute().as_uri() + "?mode=ro", uri=True, timeout=10)) as conn:
            return _held(conn)
    except sqlite3.Error:
        return None


def _back_up(db_path, folder, work_dir, config_path=None, now=None, usage=shutil.disk_usage, step=lambda text: None):
    """One backup now. -> {"file", "size", "texts", "left", "removed", "kept"}. Raises, with nothing removed, when anything is not right."""
    now, folder, work_dir = now or datetime.now(), _whole(folder), Path(work_dir)
    if not folder.is_dir():
        raise OSError(f"The folder {folder} cannot be reached (is the NAS on?).")
    size = Path(db_path).stat().st_size
    for place, need in ((work_dir, size * 1.2), (folder, size)):
        place.mkdir(parents=True, exist_ok=True)
        if usage(str(place)).free < need + 200_000_000:
            raise OSError(f"Not enough room in {place}.")
    stamp = now.strftime("%Y-%m-%d_%H%M")
    (folder / BACKUP).mkdir(exist_ok=True)
    target, local = folder / BACKUP / f"localsessionkeeper_{stamp}.zip", work_dir / "_for_the_backup_folder.sqlite3"
    for left_over in (folder / BACKUP).glob("localsessionkeeper_*.zip.part"):   # the program was closed halfway through one
        left_over.unlink(missing_ok=True)
    try:
        step("step 1 of 4: copying the database")
        was = _holds(db_path)
        copy_db(db_path, local)
        now_there = _holds(db_path)
        conn = sqlite3.connect(local)
        try:
            if was and was == now_there:   # v2.156: not when something was saved meanwhile: then either is right
                held = _held(conn); came_out.say("Backup", **{k: (was[k], held.get(k, -1)) for k in was})
            step("step 2 of 4: checking the copy")
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise OSError("The copy of the database does not pass its check; no backup was made.")
            step("step 3 of 4: packing it in the backup folder and reading it back")
            zip_checked(local, target, _INNER)
            step("step 4 of 4: writing the transcripts as text")
            texts, left = write_texts(conn, folder)
        finally:
            conn.close()
    finally:
        for p in (local, local.with_suffix(".part")):
            p.unlink(missing_ok=True)
    if config_path:
        copy_settings(config_path, folder, stamp)
    found = backups(folder)
    keep, removed = to_keep([t for t, _p in found], now), []
    for t, p in found:
        if t not in keep and p != target:
            p.unlink(); removed.append(p.name)
    return {"file": str(target), "size": target.stat().st_size, "texts": texts, "left": left, "removed": removed, "kept": len(found) - len(removed)}


def _is_ours(path):
    """A transcript text this program wrote."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(len(TEXT_MARK)) == TEXT_MARK
    except OSError:
        return False


def one_too_deep(folder):
    """The folder above, when the program's own Backup folder was chosen instead of the folder it is in; else None. Folders with these names prove
    nothing: there must be something the program made beside it."""
    folder = Path(folder); above = folder.parent
    if folder.name.casefold() != BACKUP.casefold() or above == folder:
        return None
    ours = backups(above) or any((above / SETTINGS).glob("config_*.json")) or any(_is_ours(p) for p in (above / TEXTS).glob("*/*.txt"))
    return above if ours else None


def made_inside(folder):
    """The files the program itself made in its folders inside that wrongly chosen folder; nothing else in there counts."""
    folder = Path(folder)
    return ([p for _t, p in sorted(backups(folder))] + sorted((folder / BACKUP / "From this PC").glob("localsessionkeeper_*.zip")) + sorted((folder / SETTINGS).glob("config_*.json")) +
            [p for p in sorted((folder / TEXTS).glob("*/*.txt")) if _is_ours(p)])


def _same_file(a, b):
    if a.stat().st_size != b.stat().st_size:
        return False
    with open(a, "rb") as f, open(b, "rb") as g:
        return _digest(f) == _digest(g)


def move_up(folder):
    """Those files go to the same place one folder up. Nothing is overwritten: the same file twice becomes one, of two texts the program wrote for one session
    the newest stays, any other stays where it is, as does one that is open or locked. -> [what stayed]"""
    folder, left = Path(folder), []
    if not _ONE.acquire(blocking=False):
        raise OSError("A backup is being made at this moment. Try again in a few minutes.")
    try:
        for p in made_inside(folder):
            target = folder.parent / p.relative_to(folder)
            try:
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True); p.rename(target)
                elif _same_file(p, target):
                    p.unlink()
                elif _is_ours(p) and _is_ours(target):
                    p.replace(target) if p.stat().st_mtime > target.stat().st_mtime else p.unlink()
                else:
                    left.append(str(p.relative_to(folder)))
            except OSError:
                left.append(str(p.relative_to(folder)))
        for part in (BACKUP, SETTINGS, TEXTS):   # the folders that are empty now
            for d in sorted((folder / part).rglob("*"), reverse=True) + [folder / part]:
                try:
                    if d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                except OSError:
                    pass
    finally:
        _ONE.release()
    return left


def copies_here(backups_dir):
    """The database copies on this PC, newest first: [(path, size, time)]."""
    out = [(p, p.stat().st_size, p.stat().st_mtime) for p in Path(backups_dir).glob("localsessionkeeper_*.sqlite3")]
    return sorted(out, key=lambda x: x[2], reverse=True)


def move_there(path, folder, bin_it):
    """A copy on this PC goes to the backup folder as a checked zip; only then bin_it(path) puts the one here in the Recycle Bin.
    -> (zip path, True when the one here is gone)."""
    path, place = Path(path), _whole(folder) / BACKUP / "From this PC"
    place.mkdir(parents=True, exist_ok=True)
    target = place / f"{path.stem} ({datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H%M}).zip"
    if not target.exists():
        zip_checked(path, target)
    else:   # moved before, but the one here stayed: it must still be the same
        with open(path, "rb") as f, zipfile.ZipFile(target) as z, z.open(path.name) as g:
            if _digest(f) != _digest(g):
                raise OSError(f"{target.name} is there already and is not the same as the copy here.")
    return target, bool(bin_it(path))
