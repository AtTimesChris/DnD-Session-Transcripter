"""v2.73: files the app leaves behind that can be made again, listed with their sizes so you can free the space.
Nothing is removed unless you say yes in the window (Queue → Free disk space…). Qt-free; tested in
tests/test_v273_fixes.py.

- Listening copies: the "louder" copies of a recording made for playback (Windows temp folder, about 400–500 MB
  each). They are made again the next time that listening option is used.
- Finished checkpoints: the progress file a transcription writes as it goes, kept after the run finished. A finished
  run's transcript is in the database, so its checkpoint is only needed for a run that was interrupted; those
  (state RUNNING / INTERRUPTED / STOPPED) are never offered."""
import json
import tempfile
import time
from pathlib import Path

FINISHED = ("COMPLETE",)


def listening_dir():
    return Path(tempfile.gettempdir()) / "LocalSessionKeeper"


def listening_copies(folder=None):
    """[(path, bytes, modified time)] of the listening copies, oldest first."""
    folder = Path(folder) if folder else listening_dir()
    if not folder.is_dir():
        return []
    out = []
    for p in folder.glob("listen_*.wav"):
        try:
            st = p.stat()
            out.append((p, st.st_size, st.st_mtime))
        except OSError:
            continue
    return sorted(out, key=lambda x: x[2])


def _state(path):
    """A checkpoint's state, read from the start of the file (they are a few MB each)."""
    try:
        with open(path, encoding="utf-8") as f:
            head = f.read(400)
        i = head.find('"state"')
        if i >= 0:
            return head[i:].split(":", 1)[1].split(",", 1)[0].strip().strip('"')
        return str(json.loads(Path(path).read_text(encoding="utf-8")).get("state") or "")
    except (OSError, ValueError, IndexError):
        return ""


def finished_checkpoints(folder, older_than_days=7, now=None):
    """[(path, bytes, modified time)] of checkpoints whose run finished, at least older_than_days old, oldest first."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    limit = (now or time.time()) - older_than_days * 86400
    out = []
    for p in folder.glob("*.checkpoint.json"):
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_mtime <= limit and _state(p) in FINISHED:
            out.append((p, st.st_size, st.st_mtime))
    return sorted(out, key=lambda x: x[2])


LOG_LIMIT = 5 * 1024 * 1024


def cut_log(path, limit=LOG_LIMIT, stamp=None):
    """v2.74: a log bigger than limit is renamed to "<name>_<date>_<time>.log" so a new one starts. Nothing is
    deleted. -> the new path of the old log, or None."""
    path = Path(path)
    try:
        if not path.exists() or path.stat().st_size <= limit:
            return None
        new = path.with_name(f"{path.stem}_{stamp or time.strftime('%Y%m%d_%H%M%S')}{path.suffix}")
        path.rename(new)
        return new
    except OSError:
        return None


def old_logs(folder, name="LocalSessionKeeper"):
    """[(path, bytes, modified time)] of the logs put aside by cut_log, oldest first (never the log in use)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    out = []
    for p in folder.glob(f"{name}_*.log"):
        try:
            st = p.stat()
            out.append((p, st.st_size, st.st_mtime))
        except OSError:
            continue
    return sorted(out, key=lambda x: x[2])


def size_text(n):
    n = float(n or 0)
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1024.0


def remove(files, in_use=()):
    """Delete the listed files (not one that is in use). -> (removed count, bytes freed, [paths that could not go])."""
    busy = {str(Path(p)) for p in in_use or ()}
    done, freed, failed = 0, 0, []
    for p, size, _t in files:
        if str(Path(p)) in busy:
            failed.append(p); continue
        try:
            Path(p).unlink()
            done += 1; freed += int(size or 0)
        except OSError:
            failed.append(p)
    return done, freed, failed
