"""v2.88: backups in a folder of your choice, for instance on a NAS (File → Backup folder…). Qt-free.

    Backup\\localsessionkeeper_2026-12-22_1745.zip     the whole database, checked after writing, each one complete on its own
    Settings\\config_2026-12-22_1745.json              the settings, when they changed
    Current Transcriptions\\<campaign>\\<session>.txt   the newest transcript of every session, to read without the program

Each backup stands alone on purpose: with only the differences kept, one bad file would spoil every later backup.
How long they stay: the newest 7, the last one of each of the past 8 weeks, and the last one of every month for good. The rule only
ever touches files with this program's own backup name; copies moved here from this PC, and anything else in the folder, stay."""
import hashlib
import json
import re
import shutil
import sqlite3
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from .run_checks import copy_db
from .transcript_search import speaker_name

BACKUP, SETTINGS, TEXTS = "Backup", "Settings", "Current Transcriptions"
KEEP_NEWEST, KEEP_WEEKS = 7, 8
RULE = (f"Kept there: the newest {KEEP_NEWEST} backups, the last one of each of the past {KEEP_WEEKS} weeks, and the last one of every month "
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
    found = [(made_at(p), p) for p in (Path(folder) / BACKUP).glob("localsessionkeeper_*.zip")]
    return sorted(((t, p) for t, p in found if t), reverse=True)


def to_keep(times, now):
    """Which of these times stay (see RULE)."""
    times = sorted(set(times), reverse=True)
    keep, weeks, months = set(times[:KEEP_NEWEST]), set(), set()
    for t in times:
        week, month = tuple(t.isocalendar())[:2], (t.year, t.month)
        if week not in weeks and t >= now - timedelta(weeks=KEEP_WEEKS):
            keep.add(t)
        if month not in months:
            keep.add(t)
        weeks.add(week); months.add(month)
    return keep


def due(folder, now=None):
    """True when no backup was made today."""
    last = backups(folder)[:1]
    return not last or last[0][0].date() < (now or datetime.now()).date()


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


def safe_name(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text or "")).strip(" .") or "Untitled"


def _clock(seconds):
    s = int(float(seconds or 0))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def transcript_text(session, segments, speaker_map, made):
    """The transcript as plain text: time, who, words; ✓ for Reviewed."""
    done = sum(1 for s in segments if s.get("speaker_confirmed"))
    lines = [f"{TEXT_MARK} · {session} · {len(segments)} lines, {done} Reviewed (✓) · version of {made}", ""]
    for s in segments:
        who = speaker_name(s.get("speaker_id"), speaker_map) or "?"
        lines.append(f"{_clock(s.get('start'))} {'✓' if s.get('speaker_confirmed') else ' '} {who}: {' '.join(str(s.get('text') or '').split())}")
    return "\n".join(lines) + "\n"


def write_texts(conn, folder):
    """The newest transcript of every session, written only where it changed. -> (written, [names left alone])."""
    written, left, used = 0, [], set()
    rows = conn.execute("SELECT r.id, r.filename, c.name FROM recordings r JOIN campaigns c ON c.id=r.campaign_id ORDER BY c.name, r.filename, r.id").fetchall()
    for rid, filename, campaign in rows:
        run = conn.execute("SELECT segments_json, speaker_map_json, created_at FROM transcript_runs WHERE recording_id=? "
                           "ORDER BY created_at DESC, rowid DESC LIMIT 1", (rid,)).fetchone()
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


def back_up(*args, **kwargs):
    """One backup now (_back_up); never two at once: the daily one and Back up now use the same work file."""
    if not _ONE.acquire(blocking=False):
        raise OSError("A backup is being made already. Try again in a few minutes.")
    try:
        return _back_up(*args, **kwargs)
    finally:
        _ONE.release()


def _back_up(db_path, folder, work_dir, config_path=None, now=None, usage=shutil.disk_usage):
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
        copy_db(db_path, local)
        conn = sqlite3.connect(local)
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise OSError("The copy of the database does not pass its check; no backup was made.")
            zip_checked(local, target, _INNER)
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
