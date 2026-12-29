"""v2.89: Campaign → Player Assignment… (called People until v2.92): who plays whom in this campaign (people.py), with the character sheet, the sessions
played and the voice learned; and the list the editor offers in a speaker's Player cell."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMessageBox, QPushButton,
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
    notice_name = "Player Assignment"

    def __init__(self, db, campaign_id, campaign_name="", parent=None, player=""):
        super().__init__(parent)
        self.db, self.campaign_id = db, campaign_id
        self.setWindowTitle(f"Player Assignment · {campaign_name}" if campaign_name else "Player Assignment")
        from .window_state import fit_screen; fit_screen(self, 1240, 700)
        layout = QVBoxLayout(self)
        about = QLabel("Everybody at the table of this campaign, put together from your transcripts and Campaign names. In the editor, a click on a speaker's Player offers "
                       "these people, and role, nicknames and character are filled in with the name. The voices learned belong to the player's name, so use the same name in every campaign.")
        about.setWordWrap(True); layout.addWidget(about)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["Player", "Role", "Nicknames", "Character now", "Character's other names", "Earlier characters", "Voice learned", "Sessions", "Offer"])
        for c, tip in ((NICK, "How the others call this player, with commas between."), (CHARACTER, "The character they play now. Rolls and stats of this player go to it."),
                       (ALSO, "Short names and nicknames of the character (kept in Campaign names), with commas between."),
                       (EARLIER, "Characters they played before in this campaign, for you to look up."),
                       (VOICE, "From how many transcripts this voice was learned. The program compares a new recording with it to name the speakers; select a player to read more below."), (SHOWN, "Off: this person is no longer offered in the editor. Nothing is removed.")):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        head = self.table.horizontalHeader(); head.setMinimumSectionSize(60)
        for c in range(9):
            head.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        for c in (NICK, CHARACTER, ALSO, EARLIER):   # as wide as the window allows, never too narrow to read
            head.setSectionResizeMode(c, QHeaderView.Interactive); self.table.setColumnWidth(c, 190)
        head.setStretchLastSection(True)
        self.table.verticalHeader().hide(); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.table, 1)
        self._read_names()
        # v2.92: what belongs to the selected player
        self.about = QLabel(); self.about.setTextFormat(Qt.RichText); self.about.setWordWrap(True); self.about.setAlignment(Qt.AlignTop | Qt.AlignLeft); self.about.setMinimumHeight(150)
        self.about.setTextInteractionFlags(Qt.TextSelectableByMouse); layout.addWidget(self.about)
        row = QHBoxLayout()
        self.history_btn = QPushButton("Character history…"); self.history_btn.setAutoDefault(False); self.history_btn.clicked.connect(self.character_history)
        self.history_btn.setToolTip("Every refresh of the characters from D&D Beyond, newest first: level, hit points, spells, items and what changed.")
        self.sheets_btn = QPushButton("Character sheets…"); self.sheets_btn.setAutoDefault(False); self.sheets_btn.clicked.connect(self.character_sheets)
        self.sheets_btn.setToolTip("Campaign names and character sheets: link a character with its D&D Beyond sheet, or refresh the sheets.")
        self.file_btn = QPushButton("Import character file…"); self.file_btn.setAutoDefault(False); self.file_btn.clicked.connect(self.import_file)
        self.file_btn.setToolTip("Read back a .json file that Character history → Save full character file… wrote: the sheet is there again, without D&D Beyond.")
        self.cast_btn = QPushButton("Who was in which session…"); self.cast_btn.setAutoDefault(False); self.cast_btn.clicked.connect(self.session_cast)
        self.cast_btn.setToolTip("Every session with everybody in it: change who was there, or which character they played that evening.")
        row.addWidget(self.cast_btn); row.addWidget(self.history_btn); row.addWidget(self.sheets_btn); row.addWidget(self.file_btn); row.addStretch(); layout.addLayout(row)
        self.note = tone(QLabel(""), "dim"); self.note.setWordWrap(True); layout.addWidget(self.note)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Add person"); self.add_btn.setAutoDefault(False); self.add_btn.clicked.connect(self.add_person)
        self.save_btn = QPushButton("Save && close"); self.save_btn.setDefault(True); self.save_btn.clicked.connect(self.save)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        row.addWidget(self.add_btn); row.addStretch(); row.addWidget(self.save_btn); row.addWidget(cancel); layout.addLayout(row)
        self.first = pp.load(db, campaign_id)
        self.sessions, self.cells = pp.attendance(db, campaign_id, self.first); self._read_sheets()
        self.table.currentCellChanged.connect(lambda *_: self.show_about())
        for p in self.first:
            self._put(p)
        if self.first:
            self.table.selectRow(next((r for r, p in enumerate(self.first) if p["player"].casefold() == player.casefold()), 0))
        self.show_about()
        self.note.setText("Nothing is saved until you press Save. A character that is not in Campaign names yet can be typed too; add it there for its other names."
                          if self.first else "Nobody yet: add the people at your table, and they are offered in the editor from the first session on.")
        from .window_state import remember, separate; remember(self); separate(self)
        from .notices import attach; attach(self)

    def _read_names(self):
        """Campaign names as they are now: every name, the characters to choose from, and each one's other names."""
        entries = self.db.campaign_dictionary_entries(self.campaign_id)
        self.known = [str(e["canonical_name"]) for e in entries]
        self.also = {str(e["canonical_name"]).casefold(): str(e["also_known_as"] or "") for e in entries}
        self.characters = sorted({str(e["canonical_name"]) for e in entries if str(e["category"] or "") == "Character"}, key=str.casefold)

    # ---- v2.92: the selected player
    def _read_sheets(self):
        self.sheets = pp.sheets(self.db, self.campaign_id)

    def show_about(self):
        import html
        from .session_list import format_day
        r = self.table.currentRow()
        if r < 0 or not self.table.item(r, PLAYER) or not self.table.item(r, PLAYER).text().strip():
            self.about.setText("<i>Select a player to see their character sheet, the sessions they played and their voice.</i>"); return
        name, who = self.table.item(r, PLAYER).text().strip(), self.table.cellWidget(r, CHARACTER).currentText().strip()
        p = next((x for x in self.first if x["player"].casefold() == name.casefold()), None)
        unheard = [s["title"] for s in self.sessions if (c := self.cells.get((s["id"], name.casefold()))) and c["here"] and not c["heard"]]
        safe, out = html.escape, [f"<b>{html.escape(name)}</b>"]
        if who and self.table.cellWidget(r, ROLE).currentText() in pp.PLAYS:
            sheet = self.sheets.get(who.casefold())
            line = pp.sheet_line(sheet[0]) if sheet else ""
            out.append(f"<b>Plays {safe(who)}:</b> " + (safe(line) + (f" · D&amp;D Beyond sheet of {format_day(sheet[1])}" if sheet[1] else "") if line else
                       "the D&amp;D Beyond sheet is linked but was not read yet: Character sheets… → refresh." if sheet else
                       "no D&amp;D Beyond sheet is linked yet: Character sheets… → import it with its link."))
        for x in pp.played(self.sessions, self.cells, name):
            days = [d for _t, d in x["sessions"] if d]
            dm = self.table.cellWidget(r, ROLE).currentText() == "DM"
            out.append(f"<b>{safe(x['character'] or ('Leads the game' if dm else 'No character set'))}</b> in {len(x['sessions'])} of {len(self.sessions)} session(s)" + (f", {format_day(days[0])} to {format_day(days[-1])}" if len(days) > 1 else f", {format_day(days[0])}" if days else "") +
                       ": " + safe(", ".join(t for t, _d in x["sessions"][:14])) + (" …" if len(x["sessions"]) > 14 else ""))
        if unheard:
            out.append(f"<b>Counted as there, though no transcript names them yet:</b> {safe(', '.join(unheard))}. Who was in which session… changes it.")
        if p and p["voices"]:
            n = p.get("voice_runs") or p["voices"]
            out.append(f"<b>Voice:</b> learned from {n} transcript(s), {p['seconds'] / 60:.0f} minutes of Reviewed speech" + (f", though {safe(name)} is in {p['sessions']}" if p["sessions"] > n else "") +
                       ". Each transcript adds one sample when you tick this player's lines Reviewed there and close the editor; the newest 8 are kept. A few from different evenings make the speaker names in a new recording surer.")
        else:
            out.append("<b>Voice:</b> not learned yet. Tick some of this player's lines Reviewed in a transcript and close the editor.")
        self.about.setText("<br>".join(out))

    def character_history(self):
        from .character_history_dialog import CharacterHistoryDialog
        CharacterHistoryDialog(self.db, self.campaign_id, self).exec()

    def _sessions_of(self, player):
        n = sum(self.cells.get((s["id"], player.casefold()), {}).get("here", False) for s in self.sessions)
        return f"{n} of {len(self.sessions)}" if n else ""

    def session_cast(self):
        from .session_cast_window import SessionCastWindow
        now = {p["player"].casefold(): p for p in self.values()}
        people = [{**p, **{k: v for k, v in now.get(p["player"].casefold(), {}).items() if k != "character"}} for p in self.first]   # a character changed here counts from Save on
        if SessionCastWindow(self.db, self.campaign_id, people, self.characters, self).exec():
            self.sessions, self.cells = pp.attendance(self.db, self.campaign_id, self.first)
            for r in range(self.table.rowCount()):
                self.table.item(r, SESSIONS).setText(self._sessions_of(self.table.item(r, PLAYER).text().strip()))
            self.show_about()

    def import_file(self):
        from .character_file_dialog import import_file
        got = import_file(self, self.db, self.campaign_id)
        if got:
            self._names_changed()
            self.note.setText(f"{got[0]}: " + ("the sheet is kept in Character history." if got[1] else "this sheet was kept already.") + " Choose them under Character now for the player who plays them.")

    def character_sheets(self):
        from .campaign_dictionary import CampaignDictionaryDialog
        CampaignDictionaryDialog(self.db, self.campaign_id, self).exec()
        self._names_changed()

    def _names_changed(self):
        before = self.also; self._read_names()   # v2.95.1: what you changed there is not undone by Save here
        for r in range(self.table.rowCount()):
            box, item = self.table.cellWidget(r, CHARACTER), self.table.item(r, ALSO)
            who = box.currentText().strip()
            box.blockSignals(True); box.clear(); box.addItem(""); box.addItems(self.characters); box.setCurrentText(who); box.blockSignals(False)
            if item.text().strip() == before.get(who.casefold(), "").strip():
                item.setText(self.also.get(who.casefold(), ""))
        self._read_sheets(); self.show_about()

    def _put(self, p):
        r = self.table.rowCount(); self.table.insertRow(r)
        for c, text in ((PLAYER, p["player"]), (NICK, p["nicknames"]), (ALSO, p["also"]), (EARLIER, p["other_characters"]),
                        (VOICE, f"learned ({p.get('voice_runs') or p['voices']} transcripts)" if p["voices"] else "not yet"), (SESSIONS, self._sessions_of(p["player"]))):
            item = QTableWidgetItem(text)
            if c in (VOICE, SESSIONS) or (c == PLAYER and text):   # a name is what voices and transcripts go by: it is not renamed here
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, c, item)
        role = QComboBox(); role.addItems(ROLES); role.setCurrentText(p["role"] if p["role"] in ROLES else "Player"); self.table.setCellWidget(r, ROLE, role)
        who = QComboBox(); who.setEditable(True); who.setCompleter(None); who.addItem(""); who.addItems(self.characters); who.setCurrentText(p["character"]); self.table.setCellWidget(r, CHARACTER, who)
        role.currentTextChanged.connect(lambda t, w=who: w.setEnabled(t in pp.PLAYS)); who.setEnabled(role.currentText() in pp.PLAYS)
        who.currentTextChanged.connect(lambda t, item=self.table.item(r, ALSO): item.setText(self.also.get(t.strip().casefold(), "")))   # each character has its own
        who.currentTextChanged.connect(lambda *_: self.show_about()); role.currentTextChanged.connect(lambda *_: self.show_about())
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
            QMessageBox.information(self, "Player Assignment", "Please put this right first:\n\n" + "\n".join(wrong)); return
        for p in people:
            if " ".join(p["also"].split()) == " ".join(self.also.get(p["character"].casefold(), "").split()):
                p.pop("also")   # not changed here: Campaign names stays as it is
        rows = {}
        for p in people:   # v2.135: another character from some evening on; the sessions before keep the old one
            old = was.get(p["player"].casefold())
            if not (old and self.sessions and p["role"] in pp.PLAYS and old["role"] in pp.PLAYS and old["character"] and p["character"]) or pp._spelled_alike(old["character"], p["character"]):
                continue
            titles = [s["title"] for s in self.sessions]
            options = [f"The next session (the {len(titles)} so far keep {old['character']})", *titles[1:], f"Every session ({old['character']} was a mistake)"]
            choice, ok = QInputDialog.getItem(self, "Player Assignment", f"From which session on does {p['player']} play {p['character']}?", options, 0, False)
            if not ok:
                return
            at = options.index(choice)
            before = self.sessions if at == 0 else [] if at == len(options) - 1 else self.sessions[:at]
            key = p["player"].casefold()
            rows.update({(s["id"], p["player"]): (True, old["character"]) for s in before if self.cells[s["id"], key]["here"] and self.cells[s["id"], key]["character"] == old["character"]})
            if before and old["character"].casefold() not in {x.casefold() for x in pp._parts(p["other_characters"])}:
                p["other_characters"] = ", ".join([*pp._parts(p["other_characters"]), old["character"]])
        self.db.save_people(self.campaign_id, people); self.db.save_session_cast(rows)
        if lost:
            QMessageBox.information(self, "Player Assignment", "Saved. Only these other names could not be kept, because the character is not in Campaign names yet:\n\n" + "\n".join(lost) +
                                    "\n\nAdd the character there first, then fill them in again.")
        result("People saved", f"{len(people)} people", f"{sum(bool(p['character']) for p in people)} with a character")
        self.accept()
