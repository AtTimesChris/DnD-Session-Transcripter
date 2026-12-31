"""v2.150: the backup to your folder while Local SessionKeeper is closed (Qt-free). The watcher (phone_door) runs it on a thread of its own.

The program's own daily backup is made a minute after its start, so what you do that evening is not in it until you open the program again. The watcher
looks now and then: is the program closed, and is there work that no backup has yet, then it makes one, the same way (backup_folder). It reads the
folder and whether you want this from config.json, only reads the database, and never makes one while the program is open. A NAS that is off is tried
again at the next look. What came of it is in data/watcher_backup.json, for the Backup folder window, and in logs/phone_link.log."""
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

LOOK_EVERY = 10 * 60
REPORT = "watcher_backup.json"
log = logging.getLogger("localsessionkeeper")


def is_open(pipe):
    """Is the program open? Its pipe is there from before it opens the database until it ends; only looked for, so nothing in the program happens."""
    if not pipe:
        return True   # not known: then nothing is done
    try:
        return str(pipe) in os.listdir("\\\\.\\pipe\\")
    except OSError:
        return True


def report(data_dir):
    """What the watcher did last: {"at", "file", "size"} or {"at", "failed"}; {} when it never did. "covered": the work up to then is in a backup."""
    try:
        d = json.loads((Path(data_dir) / REPORT).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class Keeper:
    def __init__(self, root, pipe, open_now=is_open, now=datetime.now):
        self.root, self.pipe, self.open_now, self.now, self._said = Path(root), pipe, open_now, now, ""

    def _settings(self):
        d = json.loads((self.root / "config.json").read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}

    def look(self):
        """One look. -> what was done, or "" for nothing."""
        from . import backup_folder as bf
        data = None
        try:
            if self.open_now(self.pipe):
                self._said = ""; return ""   # the next time it is closed, what goes wrong is said again
            cfg = self._settings()
            folder, data = cfg.get("backup_folder"), self.root / str(cfg.get("data_dir") or "data")
            db = data / "localsessionkeeper.sqlite3"
            if not folder or not cfg.get("backup_folder_daily", True) or not db.is_file():
                return ""
            written = bf.changed_at(db).isoformat()
            if not Path(folder).is_dir():
                if written <= str(report(data).get("covered") or ""):
                    return ""   # nothing new: a NAS that is off is no fault
                raise OSError(f"The folder {folder} cannot be reached (is the NAS on?).")
            if not bf.wanted(db, folder, self.now()):
                old = report(data)
                if not bf.behind(db, folder) and (old.get("failed") or old.get("covered") != written):
                    self._said = ""; self._write(data, {**({} if old.get("failed") else old), "covered": written})
                return ""
            done = bf.back_up(db, folder, self.root / str(cfg.get("backups_dir") or "backups"), self.root / "config.json", now=self.now())
        except bf.Busy:
            return ""
        except Exception as exc:   # said once, tried again at the next look
            if str(exc) != self._said:
                self._said = str(exc); log.warning("Backup by the watcher: not made: %s", exc)
                self._tell(data, {"failed": str(exc)})
            return ""
        self._said = ""; self._tell(data, {"file": Path(done["file"]).name, "size": done["size"], "covered": written})
        log.info("Backup by the watcher: %s, %.0f MB, read back and the same", Path(done["file"]).name, done["size"] / 1e6)
        return done["file"]

    def _tell(self, data, what):
        if data is not None:
            keep = {k: v for k, v in report(data).items() if k == "covered"}
            self._write(data, {**keep, "at": self.now().isoformat(timespec="seconds"), **what})

    def _write(self, data, what):
        try:
            (data / REPORT).write_text(json.dumps(what), encoding="utf-8")
        except OSError:
            log.warning("Backup by the watcher: its note could not be written", exc_info=True)

    def run(self, wait=time.sleep):
        while True:
            wait(LOOK_EVERY); self.look()
