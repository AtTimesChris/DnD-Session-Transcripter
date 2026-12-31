"""v2.88: File → Backup folder… (backup_folder.py does the work): where the backups go, back up now, and moving the copies on this PC there."""
from pathlib import Path

from PySide6.QtCore import QFile
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)
from PySide6.QtCore import Qt

from . import backup_folder as bf
from .activity_log import result
from .background import run_blocking_in_thread, step
from .cleanup import size_text
from .theme import tone


def to_bin(path):
    return QFile.moveToTrash(str(path))


class BackupWindow(QDialog):
    notice_name = "Backup folder"

    def __init__(self, config, db_path, config_path, parent=None):
        super().__init__(parent)
        self.config, self.db_path, self.config_path = config, db_path, config_path
        self.setWindowTitle("Backup folder"); self.resize(760, 560)
        layout = QVBoxLayout(self)
        about = QLabel("Backups in a folder of your choice, for instance on a NAS: the whole database as a zip that is read back and compared, your settings "
                       "when they changed, and the most Reviewed transcript of every session as a text file you can read without the program.")
        about.setWordWrap(True); layout.addWidget(about)
        row = QHBoxLayout(); row.addWidget(QLabel("Folder:"))
        self.folder = QLineEdit(str(config.get("backup_folder") or "")); self.folder.setPlaceholderText("Choose a folder (the program makes its own folders inside)")
        self.browse_btn = QPushButton("Browse…"); self.browse_btn.clicked.connect(self._browse)
        row.addWidget(self.folder, 1); row.addWidget(self.browse_btn); layout.addLayout(row)
        self.daily = QCheckBox("By itself: once a day when the program is open, and after your work when it is closed"); self.daily.setChecked(bool(config.get("backup_folder_daily", True)))
        layout.addWidget(self.daily)
        self.closed = tone(QLabel(), "dim"); self.closed.setWordWrap(True); layout.addWidget(self.closed)
        rule = tone(QLabel(bf.RULE), "dim"); rule.setWordWrap(True); layout.addWidget(rule)
        self.there = QLabel(); self.there.setWordWrap(True); layout.addWidget(self.there)
        row = QHBoxLayout()
        self.now_btn = QPushButton("Back up now"); self.now_btn.clicked.connect(self.back_up_now)
        row.addWidget(self.now_btn); row.addStretch(); layout.addLayout(row)
        box = QGroupBox("Copies of the database on this PC"); inner = QVBoxLayout(box)
        note = tone(QLabel("The program keeps one before each new version and before long runs. Ticked ones are moved: packed in the backup folder, read back "
                           "and compared, and only then put in the Recycle Bin here."), "dim"); note.setWordWrap(True); inner.addWidget(note)
        self.copies = QListWidget(); inner.addWidget(self.copies)
        self.move_btn = QPushButton("Move ticked copies to the backup folder…"); self.move_btn.clicked.connect(self.move_ticked)
        row = QHBoxLayout(); row.addWidget(self.move_btn); row.addStretch(); inner.addLayout(row)
        layout.addWidget(box, 1)
        row = QHBoxLayout(); row.addStretch()
        close = QPushButton("Close"); close.clicked.connect(self.accept); row.addWidget(close); layout.addLayout(row)
        self.folder.editingFinished.connect(self._save); self.daily.toggled.connect(self._save)
        self.refresh()
        from .window_state import remember, separate; remember(self); separate(self)
        from PySide6.QtCore import QTimer; QTimer.singleShot(0, self, self.put_right)   # also for a folder chosen before v2.92
        from .notices import attach; attach(self)

    def _browse(self):
        chosen = QFileDialog.getExistingDirectory(self, "Backup folder", self.folder.text() or "")
        if chosen:
            self.folder.setText(chosen); self._save()

    def put_right(self):
        """v2.92: the program's own Backup folder was chosen instead of the folder it is in: a second set was made inside it. On your yes the one above is
        used, and what was made inside goes up to where it belongs."""
        folder = self._ready(); above = bf.one_too_deep(folder) if folder else None
        if above is None or str(folder) == str(self.config.get("backup_folder_as_is") or ""):
            return
        inside = bf.made_inside(folder)
        if QMessageBox.question(self, "Backup folder", f"{folder} is the program's own folder for the backups. The one to choose is the folder above it:\n{above}\n\n" +
                                (f"{len(inside)} file(s) made inside it are moved up to where the others are; nothing is overwritten.\n\n" if inside else "") + "Put this right?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            self.config["backup_folder_as_is"] = str(folder)   # v2.95.1: your No holds for this folder; it is not asked again
            from .config import save_config
            save_config(self.config); return
        try:
            left = bf.move_up(folder)
        except OSError as exc:
            QMessageBox.warning(self, "Backup folder", f"Nothing was moved: {exc}"); return
        self.folder.setText(str(above).replace("\\", "/")); self._store(); self.refresh()
        result("Backup folder put right", f"{len(inside) - len(left)} files moved up")
        if left:
            QMessageBox.information(self, "Backup folder", "These stayed where they are, because they are open in another program, or another file with that name is there already:\n" + "\n".join(left[:10]))

    def _save(self, *_):
        changed = self.folder.text().strip() != (self.config.get("backup_folder") or "")
        self._store()
        if changed:
            self.put_right()
        self.refresh()

    def _store(self):
        folder, daily = self.folder.text().strip(), self.daily.isChecked()
        if folder != (self.config.get("backup_folder") or "") or daily != bool(self.config.get("backup_folder_daily", True)):
            self.config["backup_folder"], self.config["backup_folder_daily"] = folder, daily
            from .config import save_config
            save_config(self.config)

    def _ready(self):
        folder = self.folder.text().strip()
        return folder if folder and Path(folder).is_dir() else ""

    def refresh(self):
        folder = self._ready()
        found = bf.backups(folder) if folder else []
        if not self.folder.text().strip():
            text = "No folder chosen: there are no backups outside this PC."
        elif not folder:
            text = "This folder cannot be reached now (is the NAS on?)."
        elif not found:
            text = "No backup there yet."
        else:
            text = (f"{len(found)} backup(s) there, {size_text(sum(p.stat().st_size for _t, p in found))}. "
                    f"Newest: {found[0][0]:%d %b %Y %H:%M}. Oldest: {found[-1][0]:%d %b %Y}.")
        blank = bf.blank_ones(folder) if folder else []
        if blank:
            text += f"\n⚠ {len(blank)} file(s) there hold an empty database and count for nothing; you can delete them: {', '.join(p.name for p in blank[:4])}."
        self.there.setText(text)
        self.closed.setText(self._while_closed())
        self.copies.clear()
        for n, (path, size, when) in enumerate(bf.copies_here(self.config.get("backups_dir", "backups"))):
            from datetime import datetime
            item = QListWidgetItem(f"{path.name}   {size_text(size)}   {datetime.fromtimestamp(when):%d %b %Y %H:%M}" + ("   (newest: better kept here)" if n == 0 else ""))
            item.setData(Qt.UserRole, str(path)); item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable); item.setCheckState(Qt.Unchecked if n == 0 else Qt.Checked)
            self.copies.addItem(item)
        self.now_btn.setEnabled(bool(folder)); self.move_btn.setEnabled(bool(folder) and self.copies.count() > 0)

    def _while_closed(self):
        """v2.150: what the watcher does and did."""
        from datetime import datetime
        from . import phone_door, watch_backup
        data = self.config.get("data_dir") or Path(self.db_path).parent
        if not phone_door.read(phone_door.settings_file(data)).get("on"):
            return "While the program is closed: only when the watcher runs. It is off now; File → Work from your phone…, “Let the phone's link switch this on by itself”, starts it."
        text, last = "While the program is closed, the watcher makes one when there is work that no backup has yet, at least 3 hours after the last.", watch_backup.report(data)
        try:
            when = f"{datetime.fromisoformat(last['at']):%d %b %Y %H:%M}"
        except (KeyError, ValueError):
            return text
        return text + (f" Its last try, {when}, did not work: {last['failed']} It tries again by itself." if last.get("failed") else f" Its last one: {when}, {last.get('file')}.")

    def _work(self, *args, **kwargs):
        """One job at a time: the note that blocks the window comes after 0.3 s, and Back up now could be pressed before it."""
        self.now_btn.setEnabled(False); self.move_btn.setEnabled(False); self.browse_btn.setEnabled(False)
        try:
            return run_blocking_in_thread(*args, **kwargs)
        finally:
            self.browse_btn.setEnabled(True)

    def _reached(self):
        folder = self._ready()
        if not folder:
            self.refresh(); QMessageBox.warning(self, "Backup folder", "The folder cannot be reached now (is the NAS on?). Nothing was done.")
        return folder

    def back_up_now(self):
        folder = self._reached()
        if not folder:
            return
        try:
            done = self._work(lambda: bf.back_up(self.db_path, folder, self.config.get("backups_dir", "backups"), self.config_path, step=step), parent=self, label="Making the backup and reading it back…")
        except Exception as exc:
            QMessageBox.warning(self, "Backup folder", f"No backup was made: {exc}"); self.refresh(); return
        result("Backup made", size_text(done["size"]), f"{done['texts']} transcript texts", f"{len(done['removed'])} older removed")
        self.refresh()
        from .notices import notify
        notify(told(done), self)

    def move_ticked(self):
        paths = [Path(i.data(Qt.UserRole)) for i in (self.copies.item(n) for n in range(self.copies.count())) if i.checkState() == Qt.Checked]
        if not paths:
            return
        total = size_text(sum(p.stat().st_size for p in paths))
        if QMessageBox.question(self, "Backup folder", f"Move {len(paths)} copies ({total}) to the backup folder?\n\nEach is packed there, read back and compared. "
                                "Only then the one here goes to the Recycle Bin.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        moved, stayed, folder = 0, [], self._reached()
        if not folder:
            return
        for n, path in enumerate(paths, 1):
            try:
                target, _ = self._work(bf.move_there, path, folder, lambda p: False, parent=self, label=f"Copy {n} of {len(paths)}: packing and comparing…")
                if to_bin(path):
                    moved += 1
                else:
                    stayed.append(f"{path.name}: packed there as {target.name}, but the one here could not go to the Recycle Bin")
            except Exception as exc:
                stayed.append(f"{path.name}: {exc}")
        result("Copies moved to the backup folder", f"{moved} of {len(paths)}")
        self.refresh()
        QMessageBox.information(self, "Backup folder", f"{moved} of {len(paths)} copies moved." + ("\n\nStill here:\n" + "\n".join(stayed) if stayed else
                                "\n\nThe disk space is free again when you empty the Recycle Bin."))


def told(done):
    text = f"Backup made: {Path(done['file']).name}, {size_text(done['size'])}, read back and the same. {done['texts']} transcript text(s) written."
    if done["removed"]:
        text += f" {len(done['removed'])} older one(s) removed by the rule."
    if done["left"]:
        text += f" Not written (open in another program, or a file of your own has that name): {', '.join(done['left'][:3])}."
    return text
