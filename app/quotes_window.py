"""v2.71: the Quotes window of a session: the quotes you kept (with a note each) and a ranked list of suggestions to
keep or dismiss. Opened from the editor; it reads the transcript through callbacks and never changes it.
v2.72: suggestions can be shown by kind and in time order, several can be kept together as one quote, a kept quote
can take the line before or after it, and Copy copies all or only the selected one."""
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .quotes import TAGS, clock, combine_lines, extend_text, lines_in, neighbour, quotes_markdown, said_as, shown_name, shown_text, speaker_now, suggest_quotes
from .quotes import count_choice, learn_summary, learned_weights
from .theme import tone

DISMISSED_KEY = "quotes_dismissed|{}"   # app_metadata: the line ids of suggestions you dismissed, per recording
LEARN_KEY = "quotes/learn"         # v2.77: tallies of the kinds you keep and dismiss (all campaigns: it is your taste)
WORDS_KEY = "quotes/table_words"   # v2.77: your own Table talk words
TAG_NAMES = {"funny": "funny", "campaign": "campaign", "character": "in character", "again": "said again", "called": "called a quote"}


class QuotesDialog(QDialog):
    def __init__(self, db, recording_id, run_id, lines_fn, who, play=None, go_to=None, session="", parent=None, on_change=None,
                 names=(), dm=(), characters=None):
        super().__init__(parent)
        self.db, self.recording_id, self.run_id = db, recording_id, run_id
        self.lines_fn, self.who, self.play, self.go_to, self.session, self.on_change = lines_fn, who, play, go_to, session, on_change
        self.names, self.dm = list(names or ()), set(dm or ())
        self.characters = dict(characters or {})   # v2.73: {player: character}, to credit in-character quotes
        self.setWindowTitle("Quotes" + (f": {session}" if session else "")); from .window_state import fit_screen; fit_screen(self, 1300, 960)
        lay = QVBoxLayout(self)
        intro = QLabel("Quotes you keep go into the session's notes with who said them and when. The suggestions are lines "
                       "the table reacted to, or in-character lines about the campaign; nothing is kept by itself. K keeps the "
                       "selected suggestion(s), D dismisses, Space plays. Select two or more suggestions (Ctrl- or Shift-click) "
                       "and K keeps them together as one quote. Type in the Note column to say what was going on.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        split = QSplitter(Qt.Vertical); split.setChildrenCollapsible(False)

        self.kept_box = QGroupBox("Kept"); kl = QVBoxLayout(self.kept_box)
        self.kept = QTableWidget(0, 5)
        self.kept.setHorizontalHeaderLabels(["Time", "Who", "Said", "Quote", "Note (what was going on)"])
        self.kept.horizontalHeaderItem(2).setToolTip("In character: credited to the character in notes and copies. At the table: "
                                                     "credited to the player. Grey = a guess; ⇄ Said as changes it.")
        h = self.kept.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Stretch); h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.kept.setSelectionBehavior(QAbstractItemView.SelectRows); self.kept.setSelectionMode(QAbstractItemView.SingleSelection)
        self.kept.setWordWrap(True); self.kept.itemChanged.connect(self._note_edited)
        kl.addWidget(self.kept, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("▶ Play", lambda: self._play(self._kept_item()), "Play the quote."),
                               ("Go to line", lambda: self._go(self._kept_item()), "Select the quote's first line in the editor."),
                               ("＋ Line before", lambda: self.extend_current(True), "Add the transcript line just before this quote to it (the set-up)."),
                               ("＋ Line after", lambda: self.extend_current(False), "Add the transcript line just after this quote to it (the pay-off or the reply)."),
                               ("⇄ Said as", self.toggle_said_as, "In character ⇄ at the table: who the quote is credited to "
                                "(the character or the player) in notes and copies."),
                               ("Take over the speaker", self.take_speaker, "The line of this quote has another speaker now (“now …” under Who): credit the quote to that one."),
                               ("Remove", self.remove_current, "Take it off the list. The transcript line is not touched."),
                               ("Copy all as text", self.copy_text, "Every kept quote as text (Markdown) for the session note."),
                               ("Copy selected", self.copy_selected, "Only the selected quote as text.")):
            b = QPushButton(label); b.clicked.connect(fn); b.setToolTip(tip); row.addWidget(b)
        row.addStretch(); kl.addLayout(row)
        split.addWidget(self.kept_box)

        self.sug_box = QGroupBox("Suggestions"); sl = QVBoxLayout(self.sug_box)
        top = QHBoxLayout()
        self.kind = QComboBox(); self.kind.addItem("All kinds", "")
        for tag, label in TAGS:
            self.kind.addItem(label, tag)
        self.kind.setToolTip("Show only suggestions of one kind.")
        self.order = QComboBox(); self.order.addItem("Best first", "score"); self.order.addItem("In time order", "time")
        self.order.setToolTip("Best first: the strongest signs at the top. In time order: as the session went.")
        self.table_talk = QComboBox(); self.table_talk.addItem("Table talk last", "last"); self.table_talk.addItem("Hide table talk", "hide")
        self.table_talk.setToolTip("Lines that look like talk about the game night itself (phones, breaks, sheets, rules).")
        from .window_state import get_value
        for combo, key in ((self.order, "quotes/order"), (self.table_talk, "quotes/table_talk")):
            i = combo.findData(get_value(key, combo.itemData(0)))
            combo.setCurrentIndex(max(i, 0))
        for w in (QLabel("Show"), self.kind, self.order, self.table_talk):
            top.addWidget(w)
        self.dismissed_note = QLabel(); tone(self.dismissed_note, "dim"); top.addWidget(self.dismissed_note, 1)
        sl.addLayout(top)
        self.sug = QTableWidget(0, 4); self.sug.setHorizontalHeaderLabels(["Time", "Who", "Line", "Why"])
        h = self.sug.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.sug.setEditTriggers(QAbstractItemView.NoEditTriggers); self.sug.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sug.setSelectionMode(QAbstractItemView.ExtendedSelection); self.sug.setWordWrap(True)
        self.sug.cellDoubleClicked.connect(lambda *_: self.keep_current())
        sl.addWidget(self.sug, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("Keep (K)", self.keep_current, "Keep the selected line as a quote; several selected lines are kept together as one."),
                               ("Dismiss (D)", self.dismiss_current, "Not a quote: hide the selected line(s) from this list (remembered)."),
                               ("▶ Play (Space)", lambda: self._play(self._sug_item()), "Play the line."),
                               ("Go to line", lambda: self._go(self._sug_item()), "Select the line in the editor."),
                               ("Bring back dismissed", self.restore_dismissed, "Put every dismissed suggestion of this session back on the list."),
                               ("Table talk words…", self.edit_table_words, "Your own words that mark a line as table talk "
                                "(a pet's name, a game you play between sessions). Used in every campaign."),
                               ("↻ Look again", self.refill, "Work the suggestions out again from the transcript as it is now.")):
            b = QPushButton(label); b.clicked.connect(fn); b.setToolTip(tip); row.addWidget(b)
        row.addStretch(); sl.addLayout(row)
        split.addWidget(self.sug_box); split.setSizes([260, 380])
        lay.addWidget(split, 1)
        for key, fn in (("K", self.keep_current), ("D", self.dismiss_current), ("Space", lambda: self._play(self._sug_item()))):
            QShortcut(QKeySequence(key), self.sug, activated=fn)
        self.refill()
        for combo in (self.kind, self.order, self.table_talk):
            combo.currentIndexChanged.connect(self._view_changed)
        from .window_state import finish; finish(self, layout=283)

    # ---- data ----
    def _dismissed(self):
        try:
            return set(json.loads(self.db.meta_get(DISMISSED_KEY.format(self.recording_id)) or "[]"))
        except (TypeError, ValueError):
            return set()

    def _hide(self, ids, back=()):
        """These lines are not offered (any more); those in back are again."""
        self.db.meta_set(DISMISSED_KEY.format(self.recording_id), json.dumps(sorted((self._dismissed() | set(ids)) - set(back))))

    def _learn(self):
        try:
            return dict(json.loads(self.db.meta_get(LEARN_KEY) or "{}"))
        except (TypeError, ValueError):
            return {}

    def _record(self, chosen, kept):
        """v2.77: count the kinds of the suggestions you kept or dismissed (for learned_weights)."""
        counts = self._learn()
        for s in chosen:
            counts = count_choice(counts, s, kept)
        self.db.meta_set(LEARN_KEY, json.dumps(counts))

    def _table_words(self):
        try:
            return list(json.loads(self.db.meta_get(WORDS_KEY) or "[]"))
        except (TypeError, ValueError):
            return []

    def edit_table_words(self):
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, "Table talk words", "Words that mark a line as table talk, separated by commas "
                                        "(any case, whole words):", text=", ".join(self._table_words()))
        if ok:
            words = sorted({w.strip() for w in text.split(",") if w.strip()}, key=str.casefold)
            self.db.meta_set(WORDS_KEY, json.dumps(words))
            self.refill()

    def _view_changed(self, *_):
        from .window_state import set_value
        set_value("quotes/order", self.order.currentData()); set_value("quotes/table_talk", self.table_talk.currentData())
        self.refill()

    def _lines(self):
        try:
            return list(self.lines_fn() or [])
        except Exception:
            return []

    def refill(self):
        self._filling = True
        self.quotes = self.db.quotes(self.recording_id)
        keep_kept = self.kept.currentRow()
        self.kept.setRowCount(len(self.quotes))
        grey = QColor("#8b949e"); lines = self._lines()
        for i, q in enumerate(self.quotes):
            how = said_as(q); q["now"] = speaker_now(q, lines, self.who)   # v2.155: the line was corrected after the quote was kept
            for c, v in enumerate((clock(q["start"]), shown_name(q, self.characters),
                                   "In character" if how == "character" else "At the table",
                                   shown_text(q, self.characters), q["note"])):
                it = QTableWidgetItem(v)
                if c != 4:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if c == 1 and q["now"]:
                    it.setText(f"{v}\n⚑ " + (f"a line is {q['now']['name']} now" if q["now"]["longer"] else f"now {q['now']['name']}"))
                    it.setToolTip("You gave a line of this quote another speaker after you kept it. " + ("Its names stand in the words: remove it and keep the lines again to change them."
                                  if q["now"]["longer"] else "“Take over the speaker” credits the quote to that one; nothing changes by itself."))
                if c == 2 and not q.get("said_as"):
                    it.setForeground(grey); it.setToolTip("A guess. ⇄ Said as to change it.")
                self.kept.setItem(i, c, it)
        self.kept.resizeRowsToContents()
        if self.quotes:
            self.kept.selectRow(min(max(keep_kept, 0), len(self.quotes) - 1))
        self.kept_box.setTitle(f"Kept ({len(self.quotes)})")
        kept_ids = {q["edit_id"] for q in self.quotes if q["edit_id"]}
        keep_row = self.sug.currentRow()
        gone = self._dismissed()
        counts = self._learn()
        found = suggest_quotes(self._lines(), kept=kept_ids, dismissed=gone, names=self.names, dm=self.dm, limit=0,
                               table_words=self._table_words(), weights=learned_weights(counts))   # v2.77
        self.sug_box.setToolTip(learn_summary(counts))
        every = len(found)
        tag = self.kind.currentData()
        if tag:
            found = [s for s in found if tag in s["tags"]]
        if self.table_talk.currentData() == "hide":
            found = [s for s in found if not s["table_talk"]]
        found = found[:80]
        if self.order.currentData() == "time":
            found.sort(key=lambda s: s["start"])
        self.items = found
        self.sug.setRowCount(len(self.items))
        grey = QColor("#8b949e")
        for i, s in enumerate(self.items):
            who = self.who(s["speaker_id"]) if s["speaker_id"] else ""
            why = "; ".join(s["why"])
            for c, v in enumerate((clock(s["start"]), who + (" ✓" if s["reviewed"] else ""), s["text"], why)):
                it = QTableWidgetItem(v)
                if c in (0, 3) or s["table_talk"]:
                    it.setForeground(grey)
                self.sug.setItem(i, c, it)
            self.sug.item(i, 1).setToolTip("✓ = the line's speaker is ticked Reviewed" if s["reviewed"] else
                                           "The speaker of this line is not ticked Reviewed yet: check who said it.")
            self.sug.item(i, 3).setToolTip("Kinds: " + (", ".join(TAG_NAMES.get(t, t) for t in s["tags"]) or "none") + f" · score {s['score']}")
        self.sug.resizeRowsToContents()
        if self.items:
            self.sug.selectRow(min(max(keep_row, 0), len(self.items) - 1))
        self.sug_box.setTitle(f"Suggestions ({len(self.items)} shown of {every})")
        self.dismissed_note.setText((f"  {len(gone)} dismissed · " if gone else "  ") + learn_summary(counts))
        self._filling = False
        if self.on_change:
            self.on_change()

    def _kept_item(self):
        r = self.kept.currentRow()
        return self.quotes[r] if 0 <= r < len(self.quotes) else None

    def _sug_rows(self):
        rows = sorted({i.row() for i in self.sug.selectionModel().selectedRows()}) or ([self.sug.currentRow()] if self.sug.currentRow() >= 0 else [])
        return [self.items[r] for r in rows if 0 <= r < len(self.items)]

    def _sug_item(self):
        rows = self._sug_rows()
        return rows[0] if rows else None

    # ---- actions ----
    def keep_current(self):
        chosen = self._sug_rows()
        if not chosen:
            return
        lines = [{"_edit_id": s["edit_id"], "start": s["start"], "end": s["end"], "speaker_id": s["speaker_id"], "text": s["text"],
                  "speaker_confirmed": s["reviewed"]} for s in chosen]
        q = combine_lines(lines, self.who)
        if q:
            self._record(chosen, True)   # v2.77
            self.db.add_quote(self.recording_id, self.run_id, q["edit_id"], q["start"], q["end"], q["speaker_id"], q["speaker_name"], q["text"])
            if len(chosen) > 1:   # the other lines are part of that quote now: not offered again
                self._hide({s["edit_id"] for s in chosen[1:] if s["edit_id"]})
            self.refill()

    def dismiss_current(self):
        chosen = [s for s in self._sug_rows() if s["edit_id"]]
        if chosen:
            self._record(chosen, False)   # v2.77
            self._hide({s["edit_id"] for s in chosen})
            self.refill()

    def restore_dismissed(self):
        n = len(self._dismissed())
        self.db.meta_set(DISMISSED_KEY.format(self.recording_id), "[]")
        self.refill()
        from .notices import notify
        notify(f"{n} dismissed suggestion(s) are back on the list." if n else "Nothing was dismissed.", self)

    def extend_current(self, before):
        """v2.72: the transcript line just before (or after) the quote joins it."""
        q = self._kept_item()
        from .notices import notify
        if not q:
            notify("Select a kept quote first.", self); return
        line = neighbour(self._lines(), q["start"], q["end"], before)
        if line is None:
            notify("There is no line " + ("before" if before else "after") + " this quote.", self); return
        if len(q["text"].split("\n")) >= 12:
            notify("A quote can be up to 12 lines.", self); return
        text = extend_text(q["text"], q["speaker_name"], line, self.who, before)
        names = [n for n in (q["speaker_name"] or "Unknown").split(", ") if n]
        name = (self.who(line.get("speaker_id")) if line.get("speaker_id") else "") or "Unknown"
        if name not in names:
            names.insert(0, name) if before else names.append(name)
        start = min(float(q["start"]), float(line.get("start") or 0)); end = max(float(q["end"]), float(line.get("end") or 0))
        self.db.update_quote(q["id"], text, start, end, ", ".join(names), q["speaker_id"] if len(names) == 1 else "")
        if line.get("_edit_id"):   # v2.157: part of this quote now, as when several are kept together
            self._hide({line["_edit_id"]})
        self.refill()

    def take_speaker(self):
        """v2.155: the quote credited to who its line has now."""
        q = self._kept_item(); now = (q or {}).get("now")
        from .notices import notify
        if not now or now["longer"]:
            notify("Select a kept quote first." if not q else "This quote has several lines with the names in the words: remove it and keep those lines again."
                   if now else "This quote is credited to who its line has.", self); return
        self.db.update_quote(q["id"], q["text"], q["start"], q["end"], now["name"], now["speaker_id"]); self.refill()
        from .activity_log import result
        result("Quote credited to the line's speaker now", "quotes window")

    def remove_current(self):
        q = self._kept_item()
        if q:
            self.db.remove_quote(q["id"])
            if "\n" in q["text"]:   # v2.157: the lines that were hidden because they were part of it
                self._hide((), back=lines_in(q, self._lines()))
            self.refill()
            from .notices import notify
            notify("Quote removed from the list. The transcript line is unchanged; it can be kept again from the editor.", self)

    def toggle_said_as(self):
        """v2.73: in character ⇄ at the table for the selected kept quote (stored; a guess until you choose)."""
        q = self._kept_item()
        from .notices import notify
        if not q:
            notify("Select a kept quote first.", self); return
        new = "table" if said_as(q) == "character" else "character"
        if hasattr(self.db, "set_quote_said_as"):
            self.db.set_quote_said_as(q["id"], new)
        self.refill()

    def _note_edited(self, item):
        if getattr(self, "_filling", False) or item.column() != 4:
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
        QApplication.clipboard().setText(quotes_markdown(self.quotes, self.session, self.characters))
        from .notices import notify
        notify(f"All {len(self.quotes)} kept quote(s) copied as text.", self)

    def copy_selected(self):
        q = self._kept_item()
        from .notices import notify
        if not q:
            notify("Select a kept quote first.", self); return
        QApplication.clipboard().setText("\n".join(quotes_markdown([q], characters=self.characters).split("\n")[2:]))
        notify("The selected quote is copied as text.", self)
