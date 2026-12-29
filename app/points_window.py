"""v2.83: What happened: the session as points in order, to check and put right (editor: 📜 What happened).

Points come from the transcript (session_points), from an AI's answer loaded from a file, or from a model running on this PC
(points_ai). They are suggestions: keep, change or dismiss each. Only kept points go in the session note. The window does not
block the editor, reads it through callbacks and closes with it; nothing here changes the transcript except "Give its lines
to this person", which asks the editor to do it (one Ctrl+Z there undoes it)."""
import re
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog,
                               QCompleter, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QProgressDialog, QPushButton, QStyledItemDelegate,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from .session_points import fuller_names
from .points_text import ICON, KIND_NAMES, clock, doubts, packed, parse_points, points_text, request_text, seconds_of, words_said
from .session_points import merge, recap_text, settle_names, suggest, with_who
from .theme import tone

TIME, KIND, WHO, TEXT, STATE = range(5)
_STATE = {"suggested": "to check", "kept": "✓ kept", "dismissed": "dismissed"}
_CLOCK = re.compile(r"\d{1,2}:[0-5]\d:[0-5]\d|\d{1,3}:[0-5]\d")
_RUNNING = []   # threads still finishing their last part after the window closed


def finish_running(milliseconds=8000):
    """The program is closing: threads that were let go must end first (a QThread destroyed while it runs ends the program with an error)."""
    for thread, worker in list(_RUNNING):
        worker.abandon(); thread.wait(milliseconds)


class _ListDelegate(QStyledItemDelegate):
    """A list to choose from in a cell; Who also takes a name you type."""

    def __init__(self, choices, free, parent):
        super().__init__(parent)
        self.choices, self.free = choices, free

    def createEditor(self, parent, _option, _index):
        from .cell_list import solid
        box = solid(QComboBox(parent)); box.setEditable(self.free); box.addItems(list(self.choices()))
        box.activated.connect(lambda *_: (self.commitData.emit(box), self.closeEditor.emit(box)))
        return box

    def setEditorData(self, box, index):
        text = str(index.data(Qt.UserRole) or "")
        box.setCurrentIndex(box.findText(text))
        if self.free:
            box.setEditText(text)

    def setModelData(self, box, model, index):
        model.setData(index, box.currentText().strip(), Qt.EditRole)


class NewNamesDialog(QDialog):
    """v2.83: names found in the points (session_points.new_names): tick, correct the spelling, choose the kind. v2.142: or say that it is a name you
    have, or another one in this list: Same as. have: the names in Campaign names; heard: {name: longer forms said in the transcript}."""

    KINDS = ("NPC", "Location", "Item", "Group", "Monster / Creature", "Character", "Deity", "Event", "Game", "Other")
    NAME, KIND, SAME, HOW, TIMES, FIRST = range(6)

    def __init__(self, found, parent=None, have=(), heard=None):
        super().__init__(parent)
        self.setWindowTitle("New names"); from .window_state import fit_screen; fit_screen(self, 1150, 560); lay = QVBoxLayout(self)
        tip = QLabel("Names in the points that Campaign names does not have. The spelling may be the transcript's: double-click a name to correct it. Is it somebody you "
                     "have, or a short form? Choose or type the full name under Same as. Untick what is not a name. Names used twice or more are ticked.")
        tip.setWordWrap(True); tone(tip, "dim"); lay.addWidget(tip)
        self.table = QTableWidget(len(found), 6); self.table.setHorizontalHeaderLabels(["Name", "Kind", "Same as", "It is", "Points", "First point"])
        h = self.table.horizontalHeader(); h.setSectionResizeMode(self.FIRST, QHeaderView.Stretch)
        for c, w in ((self.NAME, 190), (self.KIND, 160), (self.SAME, 220), (self.HOW, 140), (self.TIMES, 55)):
            h.resizeSection(c, w)
        names = [f[0] for f in found]
        for r, (name, times, kind, point) in enumerate(found):
            it = QTableWidgetItem(name); it.setFlags(it.flags() | Qt.ItemIsUserCheckable); it.setCheckState(Qt.Checked if times > 1 else Qt.Unchecked)
            box = QComboBox(); box.addItems(self.KINDS); box.setCurrentText(kind)
            same = QComboBox(); same.setEditable(True); same.setInsertPolicy(QComboBox.NoInsert)
            same.addItems(list(dict.fromkeys(["", *(heard or {}).get(name, ()), *(n for n in names if n != name), *have]))); same.setCurrentIndex(0)
            same.completer().setCompletionMode(QCompleter.PopupCompletion); same.completer().setFilterMode(Qt.MatchContains)   # typing never fills in a name by itself
            same.lineEdit().setPlaceholderText("a new name")
            same.setToolTip("Empty: a new name. Otherwise the name this one belongs to: longer forms heard in this campaign first, then the others in this list, then Campaign names. "
                            "A full name you type that is not there yet is added, with the Kind of this row.")
            how = QComboBox(); how.addItems(["Another name", "A misspelling"]); how.setEnabled(False)
            how.setToolTip("Another name: both are right (also known as). A misspelling: Correct names then offers the right spelling.")
            same.currentTextChanged.connect(lambda t, it=it, how=how: self._same(t, it, how))
            self.table.setItem(r, self.NAME, it)
            for c, w in ((self.KIND, box), (self.SAME, same), (self.HOW, how)):
                self.table.setCellWidget(r, c, w)
            for c, text in ((self.TIMES, str(times)), (self.FIRST, f"{clock(point['start'])} {point['text']}")):
                cell = QTableWidgetItem(text); cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable); cell.setToolTip(text); self.table.setItem(r, c, cell)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout(); row.addStretch()
        for text, fn in (("Add the ticked names", self.accept), ("Cancel", self.reject)):
            b = QPushButton(text); b.setAutoDefault(False); b.clicked.connect(fn); row.addWidget(b)   # Enter in Same as does not add them all
        lay.addLayout(row)

    def _same(self, text, item, how):
        how.setEnabled(bool(text.strip()))
        if text.strip():
            item.setCheckState(Qt.Checked)

    def chosen(self):
        """[(name, kind, same as or "", misspelt)] of the ticked rows."""
        tidy, out = lambda t: " ".join(t.split()), []
        for r in range(self.table.rowCount()):
            it, box = self.table.item(r, self.NAME), lambda c: self.table.cellWidget(r, c)
            if it.checkState() == Qt.Checked and it.text().strip():
                out.append((tidy(it.text()), box(self.KIND).currentText(), tidy(box(self.SAME).currentText()), box(self.HOW).currentIndex() == 1))
        return out


class PointsDialog(QDialog):
    lines_to = Signal(list, str)   # edit ids, character: "Give its lines to this person"

    def __init__(self, db, recording_id, gather, play=None, go_to_time=None, session="", parent=None, busy=None, campaign_id="", model_files=None, logs=None, bar=None):
        """gather() -> {"segments", "who", "dm", "entries", "rolls", "party": [names], "people": [texts], "books": fn}, read
        afresh each time. busy() -> True while a transcription or speaker run has the graphics card. model_files() -> the model on this
        PC the recap may start itself (local_model.find), or None; logs: the folder for its log."""
        super().__init__(parent)
        self.db, self.recording_id, self.gather = db, recording_id, gather
        self.play, self.go_to_time, self.session, self.busy = play, go_to_time, session, busy
        self.campaign_id, self.model_files, self.logs, self._recap_win = campaign_id, model_files, logs, None
        self.points, self.rows, self._filling, self._thread, self._packed = [], [], False, None, None
        self._known, self._party, self._words, self._doubts, self.replaced = [], [], set(), {}, 0
        self.setWindowTitle("What happened" + (f": {session}" if session else "")); from .window_state import fit_screen; fit_screen(self, 1450, 960)
        lay = QVBoxLayout(self)
        intro = QLabel("The session as points in order. Keep (K) the right ones, put a point right by double-clicking its time, kind, person or "
                       "words, and dismiss (D) the rest. Changing the person also changes the name in the words. Only kept points go in the "
                       "Obsidian session note. New suggestions never replace a point you kept, changed or dismissed.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        self._build_top(lay)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Time", "Kind", "Who", "What happened", "State"])
        h = self.table.horizontalHeader()
        for c, w in ((TIME, 70), (KIND, 100), (WHO, 150), (STATE, 110)):
            h.resizeSection(c, w)
        h.setStretchLastSection(False); h.setSectionResizeMode(TEXT, QHeaderView.Stretch); self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)   # a letter key is K or D, not typing
        self.table.setItemDelegateForColumn(KIND, _ListDelegate(lambda: KIND_NAMES, False, self.table))
        self.table.setItemDelegateForColumn(WHO, _ListDelegate(self._names, True, self.table))
        self.table.itemChanged.connect(self._edited); lay.addWidget(self.table, 1)
        self.bar = bar   # v2.141: play_bar.PlayBar
        if bar is not None:
            lay.addWidget(bar)
        # v2.83: heights measured while the words column was still narrow left empty space in the rows: again once it has its width
        self._fit_timer = QTimer(self); self._fit_timer.setSingleShot(True); self._fit_timer.setInterval(120); self._fit_timer.timeout.connect(self._fit_rows)
        h.sectionResized.connect(lambda c, *_: self._fit_timer.start() if c in (WHO, TEXT) else None)
        self._build_buttons(lay)
        for key, fn in (("K", lambda: self.set_state("kept")), ("D", lambda: self.set_state("dismissed")), ("Space", self._play)):
            QShortcut(QKeySequence(key), self.table, activated=fn, context=Qt.WidgetShortcut)
        self.refill()
        from .window_state import remember, separate
        remember(self, layout=283); separate(self)
        from .notices import attach
        attach(self)
        if not self.points:   # the first time: start with what the transcript gives
            QTimer.singleShot(0, self, self._first_look)

    def showEvent(self, event):
        super().showEvent(event); self._fit_timer.start()

    def _fit_rows(self):
        from .activity_log import once
        self.table.resizeRowsToContents()
        if self.rows:
            once("What happened row heights", f"{len(self.rows)} rows fitted to a column of {self.table.columnWidth(TEXT)} px")

    def _first_look(self):
        if not self.db.session_points(self.recording_id):
            self.find_points()

    def _build_top(self, lay):
        top = QHBoxLayout()
        self.find_btn = QPushButton("Find points in the transcript"); self.find_btn.clicked.connect(lambda: self.find_points())
        self.find_btn.setToolTip("Looks for fights, rolls, what each character does, what the DM describes, rests and new people and places. "
                                 "Uses the roll finder's rows: open the roll finder once first.")
        self.ai_btn = QPushButton("With an AI"); menu = QMenu(self.ai_btn); menu.setToolTipsVisible(True)
        for label, tip, fn in (
                ("Save the session for an AI…", "Writes a text file with the instructions and the transcript. Give it to an AI of your choice and "
                                                "save its answer.", self.save_request),
                ("Load an AI's points…", "Reads the answer (a text file) as suggestions to check.", self.load_points),
                ("Paste an AI's points…", "The same, from text you paste.", self.paste_points),
                ("Ask a model on this PC…", "Uses a model program running on this PC (LM Studio or Ollama). Nothing leaves the PC.", self.ask_local)):
            a = menu.addAction(label); a.setToolTip(tip); a.triggered.connect(lambda _=False, f=fn: f())
        self.ai_btn.setMenu(menu)
        for b in (self.find_btn, self.ai_btn):
            b.setAutoDefault(False); top.addWidget(b)
        top.addSpacing(16); top.addWidget(QLabel("Show"))
        self.show_box = QComboBox()
        for label, key in (("To check and kept", "open"), ("To check", "suggested"), ("Kept", "kept"), ("Dismissed", "dismissed"),
                           ("⚑ Not heard in the transcript", "doubt")):
            self.show_box.addItem(label, key)
        self.show_box.currentIndexChanged.connect(lambda *_: self._fill()); top.addWidget(self.show_box)
        self.who_box = QComboBox(); self.who_box.setSizeAdjustPolicy(QComboBox.AdjustToContents); self.who_box.setToolTip("Show one person's points.")
        self.who_box.currentIndexChanged.connect(lambda *_: self._fill()); top.addWidget(self.who_box)
        self.search = QLineEdit(); self.search.setPlaceholderText("Find in the points"); self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self._fill())
        top.addWidget(self.search, 1); self.count = QLabel(); top.addWidget(self.count); lay.addLayout(top)

    def _build_buttons(self, lay):
        from .flow_layout import FlowLayout
        row = FlowLayout()
        for label, fn, tip in (
                ("✓ Keep (K)", lambda: self.set_state("kept"), "Keep the selected points: they go in the session note."),
                ("✕ Dismiss (D)", lambda: self.set_state("dismissed"), "Take the selected points out of the list; they are not offered again. "
                                                                       "Show → Dismissed lists them: Keep brings one back."),
                ("Keep all shown", self.keep_shown, "Keep every point in the list now that is still to check."),
                ("Who…", self.set_who, "Give the selected points to another person."),
                ("Join", self.join, "Make one point of the selected ones: the first one's time and person, all the words."),
                ("＋ Point…", self.add_point, "Write a point of your own."),
                ("Make a quest…", self.make_quest, "Add a quest to the campaign's list (⋯ More → Quests…) from the selected point."),
                ("Make an event…", self.make_event, "Name the stretch from the first to the last selected point: a heading in the session note (⋯ More → Events…)."),
                ("New names…", self.find_names, "People, places and items in the points that Campaign names does not have yet, to tick and add. Correct names and the "
                                                "transcriptions then know them."),
                ("▶ Play (Space)", self._play, "Play the recording at the point."),
                ("Go to", self._go, "Go to the point's line in the editor."),
                ("Give its lines to this person", self._give_lines,
                 "When the transcript has the wrong speaker: also gives the lines this point came from to the point's person in the editor. "
                 "Reviewed lines stay as they are; Ctrl+Z in the editor undoes it. Only for points found in the transcript."),
                ("Copy list", self._copy, "Copy the points shown as text."),
                ("Copy as recap", self._copy_recap, "Copy your kept points as running text, to read out or to write the recap from."),
                ("✍ Recap from kept points…", self.recap, "A model on this PC writes about ten sentences from the points you kept. Nothing leaves the PC. Each sentence shows the "
                                                          "point it comes from, to check and change. Opens the recap you have, if there is one.")):
            b = QPushButton(label); b.setToolTip(tip); b.clicked.connect(lambda _=False, f=fn: f()); b.setAutoDefault(False); row.addWidget(b)
        lay.addLayout(row)

    # ---- the list ---------------------------------------------------------------------------------------------------
    def _note(self, text):
        from .notices import notify
        notify(text, self)

    def _data(self):
        """What the editor holds now, with the transcript packed for reading; None when it cannot be read."""
        try:
            d = dict(self.gather())
        except Exception as e:
            self._note(f"The transcript could not be read: {e}"); return None
        d["packed"] = packed(d["segments"], lambda sid: d["who"](sid) or ("DM" if sid in d["dm"] else "?"))
        self._packed, self._party = d["packed"], list(d.get("party") or ())
        self._known = self._party + [str(e.get("canonical_name") or "") for e in d.get("entries") or ()]
        self._words, self._doubts = words_said(self._packed, self._known), {}
        return d

    def _names(self):
        if self._packed is None:
            self._data()
        return list(dict.fromkeys([*self._party, "Party", "DM", *sorted({p["who"] for p in self.points if p["who"]}, key=str.casefold)]))

    def refill(self, select=None):
        self.points = self.db.session_points(self.recording_id)
        check = lambda p: p["source"] == "ai" and p["state"] == "suggested" and not p["touched"]
        if self._packed is None and any(check(p) for p in self.points):
            self._data()
        for p in self.points:
            p["doubt"] = ""
            if check(p) and self._packed:   # worked out once per point: the list is filled again after every key
                if p["id"] not in self._doubts:
                    self._doubts[p["id"]] = doubts(p, self._packed, self._known, words=self._words)
                p["doubt"] = self._doubts[p["id"]]
        chosen = self.who_box.currentData()
        self.who_box.blockSignals(True); self.who_box.clear(); self.who_box.addItem("Everyone", None)
        for name in sorted({p["who"] for p in self.points}, key=str.casefold):
            self.who_box.addItem(name or "Nobody set (?)", name)
        self.who_box.setCurrentIndex(max(0, self.who_box.findData(chosen)) if chosen is not None else 0); self.who_box.blockSignals(False)
        self._fill(select)

    def _shown(self, p):
        state, who, words = self.show_box.currentData(), self.who_box.currentData(), self.search.text().strip().casefold()
        if state == "doubt":
            ok = bool(p["doubt"])
        else:
            ok = p["state"] != "dismissed" if state == "open" else p["state"] == state
        return ok and (who is None or p["who"] == who) and (not words or words in (p["text"] + " " + p["who"]).casefold())

    def _fill(self, select=None):
        self.rows = [p for p in self.points if self._shown(p)]
        self._filling = True
        self.table.setRowCount(len(self.rows))
        for r, p in enumerate(self.rows):
            cells = ((clock(p["start"]), clock(p["start"])), (f"{ICON.get(p['kind'], '•')} {p['kind']}", p["kind"]), (p["who"] or "?", p["who"]),
                     (p["text"], p["text"]), (("⚑ " if p["doubt"] else "") + _STATE[p["state"]], ""))
            for c, (shown, value) in enumerate(cells):
                it = QTableWidgetItem(shown); it.setData(Qt.UserRole, value)
                if c == STATE:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                    it.setToolTip((p["doubt"] + ". " if p["doubt"] else "") + {"ai": "From an AI", "you": "Written by you"}.get(p["source"], "Found in the transcript") + ".")
                if p["state"] == "dismissed":
                    it.setForeground(QColor(140, 140, 140))
                self.table.setItem(r, c, it)
        self.table.resizeRowsToContents()
        self._filling = False
        n = {k: sum(1 for p in self.points if p["state"] == k) for k in _STATE}
        self.count.setText(f"{len(self.rows)} shown · {n['suggested']} to check · {n['kept']} kept")
        want = [r for r, p in enumerate(self.rows) if p["id"] in (select or ())]
        if want:
            self.table.setCurrentCell(want[0], TEXT)

    def _selected(self):
        return [self.rows[r] for r in sorted({i.row() for i in self.table.selectedIndexes()}) if r < len(self.rows)]

    def _edited(self, item):
        if self._filling or not 0 <= item.row() < len(self.rows):
            return
        p, value, c = self.rows[item.row()], item.text().strip(), item.column()
        change = {}
        if c == TIME:
            if _CLOCK.fullmatch(value):
                change = {"start": seconds_of(value), "end": max(seconds_of(value), p["end"])}
            else:
                self._note("Type the time as H:MM:SS.")
        elif c == KIND and value in KIND_NAMES:
            change = {"kind": value}
        elif c == WHO:
            who = "" if value == "?" else value
            change = {"who": who, "text": with_who(p["text"], p["who"], who)}
        elif c == TEXT and value:
            change = {"text": value}
        if any(p.get(k) != v for k, v in change.items()) and not (c == TIME and value == clock(p["start"])):
            self.db.update_session_points({p["id"]: dict(change, touched=1)})
        pid = p["id"]   # filled again after the cell's own editing is finished: doing it now would delete the open list
        QTimer.singleShot(0, self, lambda: self.refill([pid]))

    def set_state(self, state):
        picked = self._selected()
        if not picked:
            return
        row = self.table.currentRow(); before = len(self.rows)
        self.db.update_session_points({p["id"]: {"state": state} for p in picked})
        self.refill()
        if self.rows:   # on to the next one, so K and D work through the list
            at = row + 1 if len(self.rows) == before else row
            self.table.setCurrentCell(max(0, min(at, len(self.rows) - 1)), TEXT)

    def keep_shown(self):
        todo = {p["id"]: {"state": "kept"} for p in self.rows if p["state"] == "suggested"}
        if todo:
            self.db.update_session_points(todo); self.refill()
            self._note(f"{len(todo)} point(s) kept.")

    def set_who(self):
        picked = self._selected()
        if not picked:
            return
        name, ok = QInputDialog.getItem(self, "Who", f"Who did it ({len(picked)} point(s))?", self._names(), 0, True)
        if ok:
            name = "" if name.strip() == "?" else name.strip()
            self.db.update_session_points({p["id"]: {"who": name, "text": with_who(p["text"], p["who"], name), "touched": 1} for p in picked})
            self.refill([picked[0]["id"]])

    def join(self):
        picked = self._selected()
        if len(picked) < 2:
            self._note("Select two or more points to join (Ctrl-click)."); return
        new = dict(picked[0], text=" ".join(p["text"] for p in picked), end=max(p["end"] for p in picked), lines=[i for p in picked for i in p["lines"]],
                   touched=1, state="kept" if any(p["state"] == "kept" for p in picked) else "suggested")
        ids = self.db.change_session_points(self.recording_id, add=[new])
        self.db.update_session_points({p["id"]: {"state": "dismissed"} for p in picked})
        self.refill(ids)

    def add_point(self):
        picked = self._selected()
        line, ok = QInputDialog.getText(self, "New point", "Time | who | what happened:", text=f"{clock(picked[0]['start']) if picked else '0:00:00'} | ? | ")
        if not ok:
            return
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 3 or not cells[2] or not _CLOCK.fullmatch(cells[0]):
            self._note("Not added: write it as time | who | what happened, with | between them."); return
        self.refill(self.db.change_session_points(self.recording_id, add=[{
            "start": seconds_of(cells[0]), "kind": "Other", "who": "" if cells[1] == "?" else cells[1], "text": " | ".join(cells[2:]),
            "state": "kept", "source": "you", "touched": 1}]))

    def make_quest(self):
        picked = self._selected()
        if not picked or not self.campaign_id:
            self._note("Select the point the quest comes from." if self.campaign_id else "Quests need the campaign: open the transcript from the main window."); return
        p = picked[0]
        name, ok = QInputDialog.getText(self, "New quest", f"{p['text']}\n\nQuest:", text=p["text"].rstrip(".")[:90])
        if ok and name.strip():
            self.db.add_quest(self.campaign_id, name.strip(), "" if p["who"] in (*self._party, "Party") else p["who"], self.recording_id, p["start"], f"{clock(p['start'])}: {p['text']}")
            self._note("Added to the campaign's quests (⋯ More → Quests…).")

    def make_event(self):
        picked = self._selected()
        if not picked:
            self._note("Select the first and the last point of the event (Ctrl-click)."); return
        start, end = picked[0]["start"], max(p["end"] for p in picked)
        name, ok = QInputDialog.getText(self, "New event", f"{clock(start)} to {clock(end)}. Title of the event:")
        if ok and name.strip():
            self.db.add_session_event(self.recording_id, start, end, name.strip())
            self._note("Event added: its kept points go under this title in the session note.")

    def _fuller(self, names, here):
        """{name: longer forms said}: in this session first, then in the campaign's others."""
        there = self.db.campaign_texts(self.campaign_id, self.recording_id)
        return {n: list(dict.fromkeys([*fuller_names(n, here), *fuller_names(n, there, 5)])) for n in names}

    def find_names(self):
        from .session_points import name_plan, new_names
        d = self._data()
        if d is None or not self.campaign_id:
            self._note("New names need the campaign: open the transcript from the main window."); return
        found = new_names([p for p in self.points if p["state"] != "dismissed"], d.get("entries") or (), [*self._party, *(d.get("people") or ())])
        if not found:
            self._note("No names in the points that Campaign names does not have."); return
        have = sorted({str(e.get("canonical_name") or "") for e in d.get("entries") or () if e.get("category") not in ("Spell", "Feat")} - {""}, key=str.casefold)
        dlg = NewNamesDialog(found, self, have, self._fuller([f[0] for f in found], d.get("segments")))
        if dlg.exec() == QDialog.Accepted:
            add, link = name_plan(dlg.chosen(), have)
            added = [n for n, kind in add if self.db.add_campaign_name(self.campaign_id, n, kind)]
            linked = [n for n, target, wrong in link if self.db.link_campaign_name(self.campaign_id, target, n, wrong)]
            from .activity_log import result as log_result
            log_result("New names from points", f"{len(found)} found", f"{len(added)} added", f"{len(linked)} linked")
            self._data(); self.refill()
            said = [f"{len(added)} name(s) added to Campaign names"] * bool(added) + [f"{len(linked)} linked to a name there"] * bool(linked)
            self._note(", ".join(said) + "." if said else "Nothing was added.")

    def _play(self):
        picked = self._selected()
        if picked and self.play:
            self.play(picked[0]["start"], max(picked[0]["end"], picked[0]["start"] + 12))

    def _go(self):
        picked = self._selected()
        if picked and self.go_to_time:
            self.go_to_time(picked[0]["start"])

    def _give_lines(self):
        picked = [p for p in self._selected() if p["lines"] and p["who"] and p["who"] != "Party"]
        if not picked:
            self._note("Select points that were found in the transcript and have one person."); return
        for p in picked:
            self.lines_to.emit(list(p["lines"]), p["who"])

    def _copy(self):
        QApplication.clipboard().setText(points_text(self.rows)); self._note(f"{len(self.rows)} point(s) copied.")

    def _copy_recap(self):
        text = recap_text(self.points)
        if not text:
            self._note("Keep some points first: the recap is made from kept points."); return
        QApplication.clipboard().setText(text); self._note("Recap copied.")

    # ---- where points come from -------------------------------------------------------------------------------------
    def take(self, new, source):
        """New suggestions into the list (session_points.merge). -> how many were added, or None when you said no."""
        existing = self.db.session_points(self.recording_id)
        add, remove = merge(existing, new)
        if source == "transcript" and any(p["source"] == "ai" and p["id"] in set(remove) for p in existing):
            if QMessageBox.question(self, "Replace the AI's points?", "There are points from an AI you have not checked yet. Points found in the "
                                    "transcript would take their place (kept, changed and dismissed ones stay).\n\nReplace them?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return None
        self.db.change_session_points(self.recording_id, add=[dict(p, source=source) for p in add], remove=remove)
        from .activity_log import result as log_result
        log_result("What happened", source, f"{len(new)} found", f"{len(add)} added", f"{len(remove)} old suggestions replaced")
        self.replaced = sum(1 for p in existing if p["id"] in set(remove) and p["source"] != source)
        self.refill()
        return len(add)

    def find_points(self):
        d = self._data()
        if d is None:
            return
        rolls = d.get("rolls") or []
        n = self.take(suggest(d["segments"], d["who"], d["dm"], d.get("entries") or (), rolls, d.get("party") or ()), "transcript")
        if n is not None:
            self._note(f"{n} point(s) to check." + ("" if rolls else " No rolls are saved for this version: open the roll finder once for fights and rolls."))

    def _request(self, d):
        names = [str(e.get("canonical_name")) for e in d.get("entries") or ()
                 if e.get("category") in ("NPC", "Location", "Group", "Item", "Monster / Creature", "Character", "Deity", "Event", "Game")]
        return {"people": d.get("people") or (), "names": names}

    def save_request(self):
        d = self._data()
        if d is None:
            return
        name = re.sub(r'[<>:"/\\|?*]+', " ", self.session or "session").strip()
        path, _f = QFileDialog.getSaveFileName(self, "Save the session for an AI", f"export/{name} - for an AI.txt", "Text (*.txt)")
        if path:
            Path(path).write_text(request_text(d["packed"], **self._request(d)), encoding="utf-8")
            self._note("Saved. It holds the whole transcript: give it only to an AI you are happy to share it with. Save the answer as a text "
                       "file and use Load an AI's points.")

    def load_points(self):
        path, _f = QFileDialog.getOpenFileName(self, "Load an AI's points", "export/AI points" if Path("export/AI points").is_dir() else "export", "Text (*.txt *.md)")
        if path:
            self.take_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"))

    def paste_points(self):
        dlg = QDialog(self); dlg.setWindowTitle("Paste an AI's points"); dlg.resize(760, 460); lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("One point per line: H:MM:SS | KIND | WHO | TEXT"))
        box = QPlainTextEdit(); lay.addWidget(box, 1)
        b = QPushButton("Add as suggestions"); b.clicked.connect(dlg.accept); lay.addWidget(b, 0, Qt.AlignRight)
        if dlg.exec() == QDialog.Accepted:
            self.take_text(box.toPlainText())

    def take_text(self, text):
        d = self._data()
        if d is None:
            return
        length = max((float(s.get("end") or 0) for s in d["segments"]), default=0.0)
        points, bad = parse_points(text, length, d.get("party") or ())
        if not points:
            self._note("No points were found in it. Each line must read: H:MM:SS | KIND | WHO | TEXT"); return
        n = self.take(settle_names(points, self._party), "ai")
        flagged = sum(1 for p in self.points if p["doubt"])
        self._note(f"{n} point(s) to check" + (f" in place of {self.replaced} found in the transcript that you had not touched" if self.replaced else "") + (f", {flagged} with a ⚑ (a number not said near that time, or a name not said at all)" if flagged else "")
                   + (f". {len(bad)} line(s) could not be read or lie outside the session." if bad else "."))

    # ---- a model on this PC -----------------------------------------------------------------------------------------
    def ask_local(self):
        from .points_ai import PointsWorker, find_local
        if self._thread is not None:
            self._note("The model is still working."); return
        if self.busy and self.busy():
            self._note("A transcription or speaker run is using the graphics card. Try again when it has finished."); return
        found = find_local()
        if not found:
            QMessageBox.information(self, "No model is running on this PC", "Start the server in LM Studio (or Ollama) with a model in it, then "
                                    "try again.\n\nOn a 10 GB graphics card a model of about 4 to 9 billion parameters in a 4-bit version fits."); return
        choices = [f"{name}: {m}" for name, _u, ms in found for m in ms]
        pairs = [(u, m) for _n, u, ms in found for m in ms]
        pick, ok = QInputDialog.getItem(self, "Ask a model on this PC", "The graphics card will be busy for several minutes. Stop ends it after the "
                                        "part it is on.\n\nModel:", choices, 0, False)
        d = self._data() if ok else None
        if d is None:
            return
        url, model = pairs[choices.index(pick)]
        books = d["books"]() if callable(d.get("books")) else ()
        terms = [str(e.get("canonical_name")) for e in d.get("entries") or () if e.get("category") in ("Spell", "Item", "Monster / Creature", "Feat")]
        self._work(PointsWorker(url, model, d["packed"], books=books, terms=terms, **self._request(d)), "What happened", self._ai_done)

    def _work(self, worker, title, done):
        """The worker on its own thread, with a window that shows how far it is and a Stop button."""
        thread = QThread(self); worker.moveToThread(thread)
        bar = QProgressDialog("Starting…", "Stop", 0, 0, self); bar.setWindowTitle(title); bar.setMinimumDuration(0)
        bar.setAutoClose(False); bar.setAutoReset(False); bar.setWindowModality(Qt.NonModal)
        bar.canceled.connect(worker.stop, Qt.DirectConnection)   # at once: the worker's own thread is busy waiting for the model
        worker.progress.connect(self._ai_progress); worker.finished.connect(done); worker.failed.connect(self._ai_failed)
        thread.started.connect(worker.run)
        for sig in (worker.finished, worker.failed):   # from the worker's own thread: it ends whatever this window is doing
            sig.connect(thread.quit, Qt.DirectConnection)
        self._thread, self._worker, self._bar, self._done_slot = thread, worker, bar, done
        thread.start(); bar.show()

    def _ai_progress(self, i, n, text):
        if self._thread is not None:
            self._bar.setMaximum(n); self._bar.setValue(i); self._bar.setLabelText(text)

    def _ai_end(self):
        bar, thread = self._bar, self._thread
        self._thread = None
        if self._recap_win is not None:
            self._recap_win.setEnabled(True)
        bar.blockSignals(True); bar.reset(); bar.close(); bar.deleteLater()
        thread.quit(); thread.wait(5000)

    def _ai_done(self, data):
        if self._thread is None:   # the window was closed at that moment
            return
        self._ai_end()
        if not data["points"]:
            self._note("The model gave no points that could be read." + (f" ({data['failed'][0]})" if data["failed"] else "")); return
        n = self.take(settle_names(data["points"], self._party), "ai")
        self._note(f"{n} point(s) to check from {data['pieces']} part(s) in {data['seconds'] // 60} min {data['seconds'] % 60} s"
                   + (" (stopped early)" if data["stopped"] else "") + (f"; {len(data['failed'])} part(s) failed" if data["failed"] else "") + ".")

    def _ai_failed(self, message):
        if self._thread is None:
            return
        self._ai_end()
        QMessageBox.warning(self, "What happened", f"The model on this PC could not be used: {message}\n\nNothing was changed.")

    # ---- the recap (v2.86) ------------------------------------------------------------------------------------------
    def kept(self):
        return sorted((p for p in self.db.session_points(self.recording_id) if p["state"] == "kept"), key=lambda p: p["start"])

    def recap(self):
        """The recap this session has, or a new one."""
        from .recap_window import saved
        if self._thread is not None:
            (self._recap_win or self)._note("The model is still working."); return
        if saved(self.db, self.recording_id):
            self.show_recap()
        else:
            self.write_recap()

    def show_recap(self):
        from .recap_window import RecapDialog
        win = self._recap_win
        if win is None:
            win = self._recap_win = RecapDialog(self.db, self.recording_id, self.kept, self.write_recap, self.play, self.go_to_time, self.session, self)
            win.setAttribute(Qt.WA_DeleteOnClose, True); win.finished.connect(lambda *_: setattr(self, "_recap_win", None))
        else:
            win.refill()
        win.show(); win.raise_(); win.activateWindow()
        return win

    def write_recap(self):
        from .points_ai import find_local
        from .recap import FEWEST
        from .recap_window import RecapWorker
        say = (self._recap_win or self)._note   # in the window you are looking at
        if self._thread is not None:
            say("The model is still working."); return
        points = self.kept()
        if len(points) < FEWEST:
            say(f"Keep at least {FEWEST} points first (K): the recap is made from the points you kept, and there are {len(points)}."); return
        from . import local_model
        if local_model.running():
            say("A recap of another session is being written. Try again in a moment."); return
        if local_model.card_in_use() or (self.busy and self.busy()):
            say("A transcription or speaker run is using the graphics card. Try again when it has finished."); return
        files = self.model_files() if self.model_files else None
        if files:
            from .local_model import LocalModel, model_name
            log = str(Path(self.logs) / "recap_model.log") if self.logs else None
            make, self._recap_model = (lambda: LocalModel(*files, log=log)), model_name(files[1])
        else:
            found = find_local()
            if not found:
                QMessageBox.information(self, "No model on this PC", "The recap needs a small language model on this PC. The app looks for llama-server.exe and a model file (*.gguf) in "
                                        "the folder overnight-models beside the program (config.json: local_model_folder), then for LM Studio or Ollama with its server on.\n\n"
                                        "Without a model: “Copy as recap” copies your kept points as running text."); return
            from .local_model import RunningModel
            _name, url, names = found[0]
            make, self._recap_model = (lambda: RunningModel(url, names[0])), names[0]
        d = self._data()
        from .recap_window import saved
        self._recap_before = saved(self.db, self.recording_id)
        if self._recap_win is not None:
            self._recap_win.setEnabled(False)   # a change made now would be lost with the old recap
        self._work(RecapWorker(make, points, (d or {}).get("party") or ()), "Recap", self._recap_done)

    def _recap_done(self, answer):
        from .activity_log import result as log_result
        from .recap_window import keep_answer, saved
        if self._thread is None:
            return
        self._ai_end()
        if answer.get("stopped"):
            (self._recap_win or self)._note("The recap was stopped: a transcription or speaker run needs the graphics card. Try again when it has finished." if answer.get("gave_way")
                                            else "Stopped. Nothing was changed."); return
        now = saved(self.db, self.recording_id)
        if now and now != self._recap_before and now.get("edited") and QMessageBox.question(
                self._recap_win or self, "The recap was changed meanwhile", "This recap was changed in another window while the new one was written.\n\nPut the new one in its place? No keeps the changed one.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            self.show_recap(); return
        keep_answer(self.db, self.recording_id, answer, self._recap_model)
        flags = sum(bool(l["doubt"]) for l in answer["lines"])
        log_result("Recap written", f"{answer['points']} points", f"{len(answer['lines'])} sentences", f"{flags} flagged", f"{answer['seconds']} s")
        win = self.show_recap()
        if answer["left_out"]:
            win._note(f"The list was too long for the model: {answer['left_out']} small point(s) were left out.")

    def done(self, code):
        if self._recap_win is not None:
            self._recap_win.close()
        if self._thread is not None:   # closed while it works: stop, and let the part it is on finish by itself
            worker, thread, self._thread = self._worker, self._thread, None
            for sig, slot in ((worker.progress, self._ai_progress), (worker.finished, self._done_slot), (worker.failed, self._ai_failed)):
                sig.disconnect(slot)
            worker.abandon()
            thread.setParent(None); pair = (thread, worker); _RUNNING.append(pair)   # finish_running() waits for it when the program closes
            thread.finished.connect(lambda: _RUNNING.remove(pair) if pair in _RUNNING else None)
            if thread.isFinished():
                _RUNNING.remove(pair)
            self._bar.blockSignals(True); self._bar.reset(); self._bar.close()
        super().done(code)
