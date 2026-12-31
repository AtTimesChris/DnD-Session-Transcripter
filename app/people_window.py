"""v2.89: Campaign → Player Assignment… (called People until v2.92): who plays whom in this campaign (people.py), with the character sheet, the sessions
played and the voice learned; and the list the editor offers in a speaker's Player cell."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import people as pp
from .activity_log import result
from .theme import tone

ROLES = ("Player", "DM", "Guest")
PLAYER, ROLE, NICK, CHARACTER, LINK, ALSO, EARLIER, VOICE, SESSIONS, SHOWN = range(10)


class PersonDelegate(QStyledItemDelegate):
    """The Player cell of the editor's speakers: a list of the campaign's people (offer(row)); another name can still be typed."""

    def __init__(self, offer, parent=None):
        super().__init__(parent); self.offer = offer

    def createEditor(self, parent, _option, index):
        from .cell_list import solid
        box = solid(QComboBox(parent)); box.setEditable(True); box.setInsertPolicy(QComboBox.NoInsert); box.setCompleter(None)   # a new name is not completed into a known one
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


class LinkCell(QWidget):
    """v2.137: a character's D&D Beyond link, to paste, and ↗ to open it."""

    def __init__(self, url="", parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(2)
        self.box = QLineEdit(); self.box.setPlaceholderText("Paste the character's link"); row.addWidget(self.box, 1)
        self.go = QPushButton("↗"); self.go.setMaximumWidth(30); self.go.setAutoDefault(False); self.go.setToolTip("Open the sheet in your browser."); self.go.clicked.connect(self.open); row.addWidget(self.go)
        self.box.textChanged.connect(self._told); self.set(url)

    def _told(self, text):
        self.go.setEnabled(good_link(text)); self.box.setToolTip(text)

    def set(self, url):
        self.box.setText(url); self.box.setCursorPosition(0); self._told(url)

    def text(self):
        return self.box.text().strip()

    def open(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        text = self.text(); QDesktopServices.openUrl(QUrl(text if "://" in text else "https://" + text))


def good_link(text):
    from .ddb_import import character_id_from_url
    try:
        return bool(character_id_from_url(str(text or "").strip()))
    except ValueError:
        return False


class PeopleWindow(QDialog):
    notice_name = "Player Assignment"

    def __init__(self, db, campaign_id, campaign_name="", parent=None, player=""):
        super().__init__(parent)
        self.db, self.campaign_id = db, campaign_id
        self.setWindowTitle(f"Player Assignment · {campaign_name}" if campaign_name else "Player Assignment")
        from .window_state import fit_screen; fit_screen(self, 1240, 700)
        layout = QVBoxLayout(self)
        about = QLabel("The one place for who plays whom. In a transcript you only choose the player of a speaker; role, nicknames, character and D&D Beyond sheet come from here. "
                       "Use the same name for a player in every campaign: their voice belongs to it.")
        about.setWordWrap(True); layout.addWidget(about)
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(["Player", "Role", "Nicknames", "Character now", "D&D Beyond sheet", "Character's other names", "Earlier characters", "Voice learned", "Sessions", "Offer"])
        for c, tip in ((NICK, "How the others call this player, with commas between."), (CHARACTER, "The character they play now. Rolls and stats of this player go to it."),
                       (ALSO, "Short names and nicknames of the character (kept in Campaign names), with commas between."),
                       (EARLIER, "Characters they played before in this campaign, for you to look up."),
                       (VOICE, "The Reviewed lines this voice was learned from, and in how many sessions. The program compares the lines of a new recording with them; select a player to read more below."),
                       (LINK, "The link of the character's sheet on D&D Beyond. The program reads level, hit points, spells and items from it."), (SHOWN, "Off: this person is no longer offered in the editor. Nothing is removed.")):
            self.table.horizontalHeaderItem(c).setToolTip(tip)
        head = self.table.horizontalHeader(); head.setMinimumSectionSize(60)
        for c in range(10):
            head.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        for c, width in ((NICK, 140), (CHARACTER, 180), (LINK, 230), (EARLIER, 160)):
            head.setSectionResizeMode(c, QHeaderView.Interactive); self.table.setColumnWidth(c, width)
        head.setSectionResizeMode(ALSO, QHeaderView.Stretch)   # takes what is left: the table fits the window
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
        self.read_btn = QPushButton("↻ Read the sheets"); self.read_btn.setAutoDefault(False); self.read_btn.clicked.connect(self.read_sheets)
        self.read_btn.setToolTip("Reads the linked characters from D&D Beyond now, for their level, hit points, spells and items. Every version is kept in Character history.")
        row.addWidget(self.cast_btn); row.addWidget(self.read_btn); row.addWidget(self.history_btn); row.addWidget(self.sheets_btn); row.addWidget(self.file_btn); row.addStretch(); layout.addLayout(row)
        self.note = tone(QLabel(""), "dim"); self.note.setWordWrap(True); layout.addWidget(self.note)
        # v2.137: transcripts that say something else than this window
        self.differ_row = QWidget(); row = QHBoxLayout(self.differ_row); row.setContentsMargins(0, 0, 0, 0)
        self.differ = tone(QLabel(), "warn"); self.differ.setWordWrap(True); row.addWidget(self.differ, 1)
        self.differ_btn = QPushButton("Show…"); self.differ_btn.setAutoDefault(False); self.differ_btn.clicked.connect(self.bring_in_line); row.addWidget(self.differ_btn); layout.addWidget(self.differ_row)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Add person"); self.add_btn.setAutoDefault(False); self.add_btn.clicked.connect(self.add_person)
        self.save_btn = QPushButton("Save && close"); self.save_btn.setDefault(True); self.save_btn.clicked.connect(self.save)
        cancel = QPushButton("Cancel"); cancel.setAutoDefault(False); cancel.clicked.connect(self.reject)
        row.addWidget(self.add_btn); row.addStretch(); row.addWidget(self.save_btn); row.addWidget(cancel); layout.addLayout(row)
        self.first = pp.load(db, campaign_id); self.voice_from = None
        self.sessions, self.cells = pp.attendance(db, campaign_id, self.first); self._read_sheets()
        self.table.currentCellChanged.connect(lambda *_: self.show_about())
        for p in self.first:
            self._put(p)
        if self.first:
            self.table.selectRow(next((r for r, p in enumerate(self.first) if p["player"].casefold() == player.casefold()), 0))
        self.table.setColumnHidden(EARLIER, not any(p["other_characters"] for p in self.first))   # only for somebody whose character died or was swapped
        self.show_about(); self.show_differences(); QTimer.singleShot(0, self, self._read_voices)   # after the window is there: it reads every Reviewed transcript
        self.note.setText("Nothing is saved until you press Save. A character that is not in Campaign names yet can be typed too; add it there for its other names."
                          if self.first else "Nobody yet: add the people at your table, and they are offered in the editor from the first session on.")
        from .window_state import finish; finish(self)

    def _read_names(self):
        """Campaign names as they are now: every name, the characters to choose from, and each one's other names."""
        entries = self.db.campaign_dictionary_entries(self.campaign_id)
        self.known = [str(e["canonical_name"]) for e in entries]
        self.also = {str(e["canonical_name"]).casefold(): str(e["also_known_as"] or "") for e in entries}
        self.links = {str(e["canonical_name"]).casefold(): str(e["source_url"] or "") for e in entries}
        self.characters = sorted({str(e["canonical_name"]) for e in entries if str(e["category"] or "") == "Character"}, key=str.casefold)

    def _link_of(self, character):
        return self.links.get(str(character or "").strip().casefold(), "")

    def _read_voices(self):
        self.voice_from = pp.voice_lines(self.db, self.campaign_id)
        for r in range(self.table.rowCount()):
            self.table.item(r, VOICE).setText(self._voice_of(self.table.item(r, PLAYER).text().strip()))
        self.show_about()

    def _voice_of(self, player):
        if self.voice_from is None:
            return "…" if player else ""
        got = self.voice_from.get(player.casefold(), []); lines = sum(n for _t, n, _s in got)
        return f"{lines:,} lines, {len(got)} session{'s' * (len(got) != 1)}" if lines >= 5 else "not yet"   # line_voice.LEAST_LINES

    def show_differences(self):
        self.found = pp.differences(self.db, self.campaign_id, self.first)
        n = len(pp.difference_lines(self.found)); self.differ_row.setVisible(bool(n))
        self.differ.setText(f"{n} place{'s' * (n != 1)} in your transcripts say{'s' * (n == 1)} something else about a player than this window does.")

    def bring_in_line(self):
        lines = pp.difference_lines(self.found)
        if self.changed_links() or [(p["player"], p["role"], p["character"]) for p in self.values()] != [(p["player"], p["role"] if p["role"] in ROLES else "Player", p["character"]) for p in self.first]:
            self.note.setText("Save your changes here first, then open this window again: the transcripts are compared with what is saved."); return
        box = QMessageBox(self); box.setWindowTitle("Player Assignment"); box.setIcon(QMessageBox.Question)
        box.setText("Give these transcripts the role and character of this window?")
        box.setInformativeText("\n".join(lines[:15]) + (f"\n… and {len(lines) - 15} more" if len(lines) > 15 else "") +
                               "\n\nNo line, time or Reviewed tick changes. If a player did play another character in one of these sessions, set it in Who was in which session… first.")
        yes = box.addButton("Bring them in line", QMessageBox.AcceptRole); box.addButton("Leave them", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return
        self.apply_differences()

    def apply_differences(self):
        busy = {e.run["id"] for e in getattr(self.parent(), "_open_editors", None) or []}
        n = self.db.bring_in_line(self.found, busy); left = len({d["run"] for d in self.found} & busy)
        result("Transcripts brought in line", f"{n} speakers", f"{left} open")
        self.first = pp.load(self.db, self.campaign_id); self.sessions, self.cells = pp.attendance(self.db, self.campaign_id, self.first)
        self.show_differences(); self.show_about()
        self.note.setText(f"{n} speaker(s) brought in line." + (f" {left} transcript(s) open in the editor were left: close them and press Show… again." if left else ""))

    def changed_links(self):
        """{character: link} typed here and not saved yet."""
        out = {}
        for r in range(self.table.rowCount()):
            who, link = self.table.cellWidget(r, CHARACTER).currentText().strip(), self.table.cellWidget(r, LINK).text()
            if who and self.table.cellWidget(r, ROLE).currentText() in pp.PLAYS and link != self._link_of(who):
                out[who] = link
        return out

    def read_sheets(self):
        """The linked characters of the players, read from D&D Beyond as in Campaign names."""
        urls = {}
        for r in range(self.table.rowCount()):
            link = self.table.cellWidget(r, LINK).text()
            if good_link(link):
                urls[link] = self.table.cellWidget(r, CHARACTER).currentText().strip()
        if not urls:
            self.note.setText("No character has a D&D Beyond link yet: paste it in the D&D Beyond sheet column."); return
        for who, link in self.changed_links().items():   # the sheet that is read must belong to its character
            if good_link(link):
                self.db.link_character_sheet(self.campaign_id, who, link)
        from datetime import datetime
        from .campaign_dictionary import CampaignDictionaryDialog
        reader = CampaignDictionaryDialog(self.db, self.campaign_id, self)
        try:
            got, wrong = reader._fetch_characters(list(urls))
        except Exception as exc:
            self._read_names(); QMessageBox.warning(self, "Player Assignment", str(exc)); return
        finally:
            reader.deleteLater()
        for x in got:
            self.db.sheet_read(self.campaign_id, x[0], datetime.now().astimezone().isoformat(timespec="minutes"))
        self._names_changed()
        self.note.setText(f"{len(got)} sheet(s) read." + (" Not read: " + "; ".join(wrong) if wrong else ""))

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
                       "the D&amp;D Beyond sheet is linked but was not read yet: ↻ Read the sheets." if sheet else
                       "no D&amp;D Beyond sheet is linked yet: paste its link in the table."))
        for x in pp.played(self.sessions, self.cells, name):
            days = [d for _t, d in x["sessions"] if d]
            dm = self.table.cellWidget(r, ROLE).currentText() == "DM"
            out.append(f"<b>{safe(x['character'] or ('Leads the game' if dm else 'No character set'))}</b> in {len(x['sessions'])} of {len(self.sessions)} session(s)" + (f", {format_day(days[0])} to {format_day(days[-1])}" if len(days) > 1 else f", {format_day(days[0])}" if days else "") +
                       ": " + safe(", ".join(t for t, _d in x["sessions"][:14])) + (" …" if len(x["sessions"]) > 14 else ""))
        if unheard:
            out.append(f"<b>Counted as there, though no transcript names them yet:</b> {safe(', '.join(unheard))}. Who was in which session… changes it.")
        got = (self.voice_from or {}).get(name.casefold(), [])
        if got:
            few = [s["title"] for s in self.sessions if self.cells.get((s["id"], name.casefold()), {}).get("here") and s["title"] not in {t for t, n, _s in got if n >= 20}]
            out.append(f"<b>Voice:</b> learned from {sum(s for _t, _n, s in got) / 60:.0f} minutes of Reviewed lines: " + safe(", ".join(f"{t} ({n})" for t, n, _s in got)) + "." +
                       (f" Twenty ticked lines or more of {safe(name)} would help most in: {safe(', '.join(few[:8]))}." if few else ""))
        elif self.voice_from is not None:
            out.append("<b>Voice:</b> not learned yet. Tick some of this player's lines Reviewed in a transcript.")
        if p and p["voices"]:
            out.append(f"Identify speakers also has {p['voices']} voice sample(s) of {safe(name)}, for telling the voices of a new recording apart. A session gives one only when a voice group in it is nearly all {safe(name)}.")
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
        before, links = self.also, self.links; self._read_names()   # v2.95.1: what you changed there is not undone by Save here
        for r in range(self.table.rowCount()):
            box, item = self.table.cellWidget(r, CHARACTER), self.table.item(r, ALSO)
            who = box.currentText().strip()
            box.blockSignals(True); box.clear(); box.addItem(""); box.addItems(self.characters); box.setCurrentText(who); box.blockSignals(False)
            if item.text().strip() == before.get(who.casefold(), "").strip():
                item.setText(self.also.get(who.casefold(), ""))
        for r in range(self.table.rowCount()):
            who, cell = self.table.cellWidget(r, CHARACTER).currentText().strip().casefold(), self.table.cellWidget(r, LINK)
            if cell.text() == links.get(who, ""):   # one typed here stays
                cell.set(self._link_of(who))
        self._read_sheets(); self.show_about()

    def _put(self, p):
        r = self.table.rowCount(); self.table.insertRow(r)
        for c, text in ((PLAYER, p["player"]), (NICK, p["nicknames"]), (ALSO, p["also"]), (EARLIER, p["other_characters"]),
                        (VOICE, self._voice_of(p["player"])), (SESSIONS, self._sessions_of(p["player"]))):
            item = QTableWidgetItem(text)
            if c in (VOICE, SESSIONS) or (c == PLAYER and text):   # a name is what voices and transcripts go by: it is not renamed here
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, c, item)
        role = QComboBox(); role.addItems(ROLES); role.setCurrentText(p["role"] if p["role"] in ROLES else "Player"); self.table.setCellWidget(r, ROLE, role)
        who = QComboBox(); who.setEditable(True); who.setCompleter(None); who.addItem(""); who.addItems(self.characters); who.setCurrentText(p["character"]); self.table.setCellWidget(r, CHARACTER, who)
        link = LinkCell(self._link_of(p["character"]) if p["role"] in pp.PLAYS else ""); self.table.setCellWidget(r, LINK, link)
        for w in (who, link):
            role.currentTextChanged.connect(lambda t, w=w: w.setEnabled(t in pp.PLAYS)); w.setEnabled(role.currentText() in pp.PLAYS)
        who.currentTextChanged.connect(lambda t, w=link: w.set(self._link_of(t)))   # each character has its own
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
        links = self.changed_links(); wrong = [*wrong, *(f"This is not the link of a D&D Beyond character ({who}): {link}" for who, link in links.items() if link and not good_link(link))]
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
            titles = pp.told_apart(self.sessions); key = p["player"].casefold()
            cells = self.cells if not old["hidden"] else pp.attendance(self.db, self.campaign_id, [{**old, "hidden": False}])[1]   # v2.157: somebody not offered has no cells in the window's own
            options = [f"The next session (the {len(titles)} so far keep {old['character']})", *titles[1:], f"Every session ({old['character']} was a mistake)"]
            choice, ok = QInputDialog.getItem(self, "Player Assignment", f"From which session on does {p['player']} play {p['character']}?", options, 0, False)
            if not ok:
                return
            at = options.index(choice)
            before = self.sessions if at == 0 else [] if at == len(options) - 1 else self.sessions[:at]
            rows.update({(s["id"], p["player"]): (True, old["character"]) for s in before if cells[s["id"], key]["here"] and cells[s["id"], key]["character"] == old["character"]})
            if before:   # v2.154: and from then on the new one, also where the transcript still names the old one
                rows.update({(s["id"], p["player"]): (True, p["character"]) for s in self.sessions[len(before):] if cells[s["id"], key]["here"] and cells[s["id"], key]["character"] == old["character"]})
            if before and old["character"].casefold() not in {x.casefold() for x in pp._parts(p["other_characters"])}:
                p["other_characters"] = ", ".join([*pp._parts(p["other_characters"]), old["character"]])
        self.db.save_people(self.campaign_id, people); self.db.save_session_cast(rows)
        for who, link in links.items():
            self.db.link_character_sheet(self.campaign_id, who, link)
        if lost:
            QMessageBox.information(self, "Player Assignment", "Saved. Only these other names could not be kept, because the character is not in Campaign names yet:\n\n" + "\n".join(lost) +
                                    "\n\nAdd the character there first, then fill them in again.")
        result("People saved", f"{len(people)} people", f"{sum(bool(p['character']) for p in people)} with a character")
        self.accept()
