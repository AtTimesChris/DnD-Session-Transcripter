"""v2.89: Campaign → People…: one row per person of the campaign (people.py), and the list the editor offers in a speaker's Player cell."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
                               QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import people as pp
from .activity_log import result
from .theme import tone

ROLES = ("Player", "DM", "Guest")
PLAYER, ROLE, NICK, CHARACTER, ALSO, EARLIER, VOICE, SESSIONS, SHOWN = range(9)


class PersonDelegate(QStyledItemDelegate):
    """The Player cell of the editor's speakers: a list of the campaign's people (offer(row)); another name can still be typed."""

    def __init__(self, offer, parent=None):
        super().__init__(parent); self.offer = offer

    def createEditor(self, parent, _option, index):
        box = QComboBox(parent); box.setEditable(True); box.setInsertPolicy(QComboBox.NoInsert); box.setCompleter(None)   # a new name is not completed into a known one
        for p in self.offer(index.row()):
            extra = p["character"] or ("" if p["role"] == "Player" else p["role"])
            box.addItem(p["player"] + (f"  ·  {extra}" if extra else ""), p["player"])
        box.setCurrentIndex(-1); box.activated.connect(lambda *_: (self.commitData.emit(box), self.closeEditor.emit(box)))
        return box

    def setEditorData(self, box, index):
        text = str(index.data() or "")
        at = box.findData(text); box.setCurrentIndex(at); box.setEditText(text)
        box.lineEdit().selectAll()

    def setModelData(self, box, model, index):
        typed = box.currentText().strip(); at = box.findText(typed, Qt.MatchFixedString)
        model.setData(index, box.itemData(at) if at >= 0 else typed)


class PeopleWindow(QDialog):
    notice_name = "People"

    def __init__(self, db, campaign_id, campaign_name="", parent=None):
        super().__init__(parent)
        self.db, self.campaign_id = db, campaign_id
        self.setWindowTitle(f"People · {campaign_name}" if campaign_name else "People")
        from .window_state import fit_screen; fit_screen(self, 1240, 560)
        layout = QVBoxLayout(self)
        about = QLabel("Everybody at the table of this campaign, put together from your transcripts and Campaign names. In the editor, a click on a speaker's Player offers "
                       "these people, and role, nicknames and character are filled in with the name. The voices learned belong to the player's name, so use the same name in every campaign.")
        about.setWordWrap(True); layout.addWidget(about)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["Player", "Role", "Nicknames", "Character now", "Character's other names", "Earlier characters", "Voice learned", "Sessions", "Offer"])
        for c, tip in ((NICK, "How the others call this player, with commas between."), (CHARACTER, "The character they play now. Rolls and stats of this player go to it."),
                       (ALSO, "Short names and nicknames of the character (kept in Campaign names), with commas between."),
                       (EARLIER, "Characters they played before in this campaign, for you to look up."),
                       (VOICE, "Voice samples learned from Reviewed lines, from all campaigns."), (SHOWN, "Off: this person is no longer offered in the editor. Nothing is removed.")):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        head = self.table.horizontalHeader(); head.setMinimumSectionSize(60)
        for c in range(9):
            head.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        for c in (NICK, CHARACTER, ALSO, EARLIER):   # as wide as the window allows, never too narrow to read
            head.setSectionResizeMode(c, QHeaderView.Interactive); self.table.setColumnWidth(c, 190)
        head.setStretchLastSection(True)
        self.table.verticalHeader().hide(); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.table, 1)
        self.known = [str(e["canonical_name"]) for e in db.campaign_dictionary_entries(campaign_id)]
        self.characters = sorted({str(e["canonical_name"]) for e in db.campaign_dictionary_entries(campaign_id) if str(e["category"] or "") == "Character"}, key=str.casefold)
        self.note = tone(QLabel(""), "dim"); self.note.setWordWrap(True); layout.addWidget(self.note)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Add person"); self.add_btn.setAutoDefault(False); self.add_btn.clicked.connect(self.add_person)
        self.save_btn = QPushButton("Save && close"); self.save_btn.setDefault(True); self.save_btn.clicked.connect(self.save)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        row.addWidget(self.add_btn); row.addStretch(); row.addWidget(self.save_btn); row.addWidget(cancel); layout.addLayout(row)
        self.first = pp.load(db, campaign_id)
        for p in self.first:
            self._put(p)
        self.note.setText("Nothing is saved until you press Save. A character that is not in Campaign names yet can be typed too; add it there for its other names."
                          if self.first else "Nobody yet: add the people at your table, and they are offered in the editor from the first session on.")
        from .window_state import remember, separate; remember(self); separate(self)
        from .notices import attach; attach(self)

    def _put(self, p):
        r = self.table.rowCount(); self.table.insertRow(r)
        for c, text in ((PLAYER, p["player"]), (NICK, p["nicknames"]), (ALSO, p["also"]), (EARLIER, p["other_characters"]),
                        (VOICE, f"{p['voices']} samples" if p["voices"] else "not yet"), (SESSIONS, str(p["sessions"] or ""))):
            item = QTableWidgetItem(text)
            if c in (VOICE, SESSIONS) or (c == PLAYER and text):   # a name is what voices and transcripts go by: it is not renamed here
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, c, item)
        role = QComboBox(); role.addItems(ROLES); role.setCurrentText(p["role"] if p["role"] in ROLES else "Player"); self.table.setCellWidget(r, ROLE, role)
        who = QComboBox(); who.setEditable(True); who.setCompleter(None); who.addItem(""); who.addItems(self.characters); who.setCurrentText(p["character"]); self.table.setCellWidget(r, CHARACTER, who)
        role.currentTextChanged.connect(lambda t, w=who: w.setEnabled(t in pp.PLAYS)); who.setEnabled(role.currentText() in pp.PLAYS)
        also = {str(e["canonical_name"]).casefold(): str(e["also_known_as"] or "") for e in self.db.campaign_dictionary_entries(self.campaign_id)}
        who.currentTextChanged.connect(lambda t, item=self.table.item(r, ALSO): item.setText(also.get(t.strip().casefold(), "")))   # each character has its own
        show = QCheckBox(); show.setChecked(not p["hidden"]); self.table.setCellWidget(r, SHOWN, show)
        return r

    def add_person(self):
        r = self._put(dict(player="", role="Player", nicknames="", character="", also="", other_characters="", voices=0, sessions=0, hidden=False))
        self.table.setCurrentCell(r, PLAYER); self.table.editItem(self.table.item(r, PLAYER))

    def values(self):
        text = lambda r, c: " ".join(self.table.item(r, c).text().split())
        out = []
        for r in range(self.table.rowCount()):
            if text(r, PLAYER):
                out.append({"player": text(r, PLAYER), "role": self.table.cellWidget(r, ROLE).currentText(), "nicknames": text(r, NICK),
                            "character": self.table.cellWidget(r, CHARACTER).currentText().strip(), "also": text(r, ALSO), "other_characters": text(r, EARLIER),
                            "hidden": not self.table.cellWidget(r, SHOWN).isChecked()})
        return out

    def save(self):
        self.table.setFocus()   # a cell still being typed in is taken
        people = self.values(); wrong = pp.problems(people)
        was = {p["player"].casefold(): p for p in self.first}
        for p in people:
            old = was.get(p["player"].casefold())
            p["clear"] = bool(old and old["character"] and (old["role"] != p["role"] or not p["character"]))
        known = {c.casefold() for c in self.known}
        lost = [f"{p['character']}: {p['also']}" for p in people if p["also"] and p["character"] and p["character"].casefold() not in known]
        if wrong:
            QMessageBox.information(self, "People", "Please put this right first:\n\n" + "\n".join(wrong)); return
        self.db.save_people(self.campaign_id, people)
        if lost:
            QMessageBox.information(self, "People", "Saved. Only these other names could not be kept, because the character is not in Campaign names yet:\n\n" + "\n".join(lost) +
                                    "\n\nAdd the character there first, then fill them in again.")
        result("People saved", f"{len(people)} people", f"{sum(bool(p['character']) for p in people)} with a character")
        self.accept()
