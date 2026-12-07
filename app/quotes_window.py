"""v2.71: the Quotes window of a session: the quotes you kept (with a note each) and a ranked list of suggestions to
keep or dismiss. Opened from the editor; it reads the transcript through callbacks and never changes it."""
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .quotes import clock, quotes_markdown, suggest_quotes
from .theme import tone

DISMISSED_KEY = "quotes_dismissed|{}"   # app_metadata: the line ids of suggestions you dismissed, per recording


class QuotesDialog(QDialog):
    def __init__(self, db, recording_id, run_id, lines_fn, who, play=None, go_to=None, session="", parent=None, on_change=None):
        super().__init__(parent)
        self.db, self.recording_id, self.run_id = db, recording_id, run_id
        self.lines_fn, self.who, self.play, self.go_to, self.session, self.on_change = lines_fn, who, play, go_to, session, on_change
        self.setWindowTitle("Quotes" + (f": {session}" if session else "")); self.resize(1100, 640)
        lay = QVBoxLayout(self)
        intro = QLabel("Quotes you keep go into the session's notes with who said them and when. The suggestions are lines "
                       "the table reacted to; nothing is kept by itself. K keeps the selected suggestion, D dismisses it, "
                       "Space plays it. Type in the Note column to say what was going on.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        split = QSplitter(Qt.Vertical); split.setChildrenCollapsible(False)

        self.kept_box = QGroupBox("Kept"); kl = QVBoxLayout(self.kept_box)
        self.kept = QTableWidget(0, 4); self.kept.setHorizontalHeaderLabels(["Time", "Who", "Quote", "Note (what was going on)"])
        h = self.kept.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.Stretch)
        self.kept.setSelectionBehavior(QAbstractItemView.SelectRows); self.kept.setSelectionMode(QAbstractItemView.SingleSelection)
        self.kept.setWordWrap(True); self.kept.itemChanged.connect(self._note_edited)
        kl.addWidget(self.kept, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("▶ Play", lambda: self._play(self._kept_item()), "Play the quote."),
                               ("Go to line", lambda: self._go(self._kept_item()), "Select the quote's line in the editor."),
                               ("Remove", self.remove_current, "Take it off the list. The transcript line is not touched."),
                               ("Copy as text", self.copy_text, "The kept quotes as text (Markdown) for the session note.")):
            b = QPushButton(label); b.clicked.connect(fn); b.setToolTip(tip); row.addWidget(b)
        row.addStretch(); kl.addLayout(row)
        split.addWidget(self.kept_box)

        self.sug_box = QGroupBox("Suggestions"); sl = QVBoxLayout(self.sug_box)
        self.sug = QTableWidget(0, 4); self.sug.setHorizontalHeaderLabels(["Time", "Who", "Line", "Why"])
        h = self.sug.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.sug.setEditTriggers(QAbstractItemView.NoEditTriggers); self.sug.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sug.setSelectionMode(QAbstractItemView.SingleSelection); self.sug.setWordWrap(True)
        self.sug.cellDoubleClicked.connect(lambda *_: self.keep_current())
        sl.addWidget(self.sug, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("Keep (K)", self.keep_current, "Keep this line as a quote."),
                               ("Dismiss (D)", self.dismiss_current, "Not a quote: hide it from this list (remembered)."),
                               ("▶ Play (Space)", lambda: self._play(self._sug_item()), "Play the line."),
                               ("Go to line", lambda: self._go(self._sug_item()), "Select the line in the editor."),
                               ("↻ Look again", self.refill, "Work the suggestions out again from the transcript as it is now.")):
            b = QPushButton(label); b.clicked.connect(fn); b.setToolTip(tip); row.addWidget(b)
        row.addStretch(); sl.addLayout(row)
        split.addWidget(self.sug_box); split.setSizes([260, 340])
        lay.addWidget(split, 1)
        for key, fn in (("K", self.keep_current), ("D", self.dismiss_current), ("Space", lambda: self._play(self._sug_item()))):
            QShortcut(QKeySequence(key), self.sug, activated=fn)
        self.refill()
        from .window_state import remember, separate
        remember(self); separate(self)
        from .notices import attach
        attach(self)

    # ---- data ----
    def _dismissed(self):
        try:
            return set(json.loads(self.db.meta_get(DISMISSED_KEY.format(self.recording_id)) or "[]"))
        except (TypeError, ValueError):
            return set()

    def refill(self):
        self._filling = True
        self.quotes = self.db.quotes(self.recording_id)
        self.kept.setRowCount(len(self.quotes))
        for i, q in enumerate(self.quotes):
            for c, v in enumerate((clock(q["start"]), q["speaker_name"], q["text"], q["note"])):
                it = QTableWidgetItem(v)
                if c != 3:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.kept.setItem(i, c, it)
        self.kept.resizeRowsToContents()
        self.kept_box.setTitle(f"Kept ({len(self.quotes)})")
        kept_ids = {q["edit_id"] for q in self.quotes if q["edit_id"]}
        try:
            lines = list(self.lines_fn() or [])
        except Exception:
            lines = []
        keep_row = self.sug.currentRow()
        self.items = suggest_quotes(lines, kept=kept_ids, dismissed=self._dismissed())
        self.sug.setRowCount(len(self.items))
        grey = QColor("#8b949e")
        for i, s in enumerate(self.items):
            who = self.who(s["speaker_id"]) if s["speaker_id"] else ""
            for c, v in enumerate((clock(s["start"]), who + (" ✓" if s["reviewed"] else ""), s["text"], "; ".join(s["why"]))):
                it = QTableWidgetItem(v)
                if c in (0, 3):
                    it.setForeground(grey)
                self.sug.setItem(i, c, it)
            self.sug.item(i, 1).setToolTip("✓ = the line's speaker is ticked Reviewed" if s["reviewed"] else
                                           "The speaker of this line is not ticked Reviewed yet: check who said it.")
        self.sug.resizeRowsToContents()
        if self.items:
            self.sug.selectRow(min(max(keep_row, 0), len(self.items) - 1))
        self.sug_box.setTitle(f"Suggestions ({len(self.items)})")
        self._filling = False
        if self.on_change:
            self.on_change()

    def _kept_item(self):
        r = self.kept.currentRow()
        return self.quotes[r] if 0 <= r < len(self.quotes) else None

    def _sug_item(self):
        r = self.sug.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    # ---- actions ----
    def keep_current(self):
        s = self._sug_item()
        if s:
            self.db.add_quote(self.recording_id, self.run_id, s["edit_id"], s["start"], s["end"], s["speaker_id"],
                              self.who(s["speaker_id"]) if s["speaker_id"] else "", s["text"])
            self.refill()

    def dismiss_current(self):
        s = self._sug_item()
        if s and s["edit_id"]:
            gone = self._dismissed(); gone.add(s["edit_id"])
            self.db.meta_set(DISMISSED_KEY.format(self.recording_id), json.dumps(sorted(gone)))
            self.refill()

    def remove_current(self):
        q = self._kept_item()
        if q:
            self.db.remove_quote(q["id"]); self.refill()
            from .notices import notify
            notify("Quote removed from the list. The transcript line is unchanged; it can be kept again from the editor.", self)

    def _note_edited(self, item):
        if getattr(self, "_filling", False) or item.column() != 3:
            return
        r = item.row()
        if 0 <= r < len(self.quotes):
            self.quotes[r]["note"] = item.text().strip()
            self.db.set_quote_note(self.quotes[r]["id"], self.quotes[r]["note"])

    def _play(self, x):
        if x and self.play:
            self.play(float(x["start"]), float(x["end"]))

    def _go(self, x):
        if x and self.go_to and x.get("edit_id"):
            self.go_to(x["edit_id"])

    def copy_text(self):
        QApplication.clipboard().setText(quotes_markdown(self.quotes, self.session))
        from .notices import notify
        notify(f"{len(self.quotes)} quote(s) copied as text.", self)
