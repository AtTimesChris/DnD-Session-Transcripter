"""v2.135: Import character file…: choose a saved file, say whose it is, and it is kept (character_files.py)."""
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QMessageBox, QVBoxLayout

from . import character_files as cf
from . import people as pp
from .activity_log import result

TITLE = "Import character file"


class CharacterFileDialog(QDialog):
    def __init__(self, db, campaign_id, file, parent=None):
        super().__init__(parent)
        self.db, self.campaign_id, self.file = db, campaign_id, file
        self.setWindowTitle(TITLE); self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        about = QLabel(f"{file['name']}: level {file['summary'].get('level')} · {pp.sheet_line(file['summary'])}"); about.setWordWrap(True); layout.addWidget(about)
        form = QFormLayout(); layout.addLayout(form)
        self.who = QComboBox(); self.who.setEditable(True); self.who.setCompleter(None)
        self.who.addItems(sorted({str(e["canonical_name"]) for e in db.campaign_dictionary_entries(campaign_id) if str(e["category"] or "") == "Character"}, key=str.casefold))
        self.who.setCurrentText(cf.whose(db, campaign_id, file)); form.addRow("Character in this campaign:", self.who)
        self.day = QDateEdit(QDate.fromString(file["day"], "yyyy-MM-dd")); self.day.setCalendarPopup(True); self.day.setDisplayFormat("d MMM yyyy"); self.day.setMaximumDate(QDate.currentDate())
        self.day.setToolTip("The day this sheet was right. The roll finder uses the sheet that fits a session's day and level."); form.addRow("The sheet as it was on:", self.day)
        note = QLabel("It is added to Character history beside the versions kept already; none of those changes. A name that is not in Campaign names yet is added there."); note.setWordWrap(True); layout.addWidget(note)
        box = QDialogButtonBox(QDialogButtonBox.Cancel); ok = box.addButton("Import", QDialogButtonBox.AcceptRole); ok.setDefault(True)
        box.accepted.connect(self.take); box.rejected.connect(self.reject); layout.addWidget(box)

    def take(self):
        self.character = " ".join(self.who.currentText().split())
        if not self.character:
            QMessageBox.information(self, TITLE, "Say which character this is."); return
        other = cf.other_sheet(self.db, self.campaign_id, self.file, self.character)
        if other and QMessageBox.question(self, TITLE, f"{self.character} is linked with another D&D Beyond sheet:\n{other}\n\nLink them with the sheet of this file instead? The versions kept of the "
                                          "other sheet stay in Character history.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.new = cf.keep(self.db, self.campaign_id, self.file, self.character, self.day.date().toString("yyyy-MM-dd"))
        result("Character file imported", self.file["id"], "new version" if self.new else "already kept")
        self.accept()


def import_file(parent, db, campaign_id):
    """(character, is it a new version) or None when nothing was imported."""
    path, _ = QFileDialog.getOpenFileName(parent, TITLE, "", "Saved character file (*.json)")
    if not path:
        return None
    try:
        file = cf.read(path)
    except (ValueError, OSError) as exc:
        QMessageBox.warning(parent, TITLE, str(exc)); return None
    dlg = CharacterFileDialog(db, campaign_id, file, parent)
    return (dlg.character, dlg.new) if dlg.exec() else None
