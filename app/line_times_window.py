"""v2.137: Transcript → Tidy times…: the lines whose start or end looks wrong (line_times), to listen to one at a time or to take the clear ones together.
Nothing is changed before you press Take it (or Take all clear ones, which asks once and never touches a Reviewed line)."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .activity_log import result
from .theme import tone

GROUPS = [("Not Reviewed yet", lambda r: not r["reviewed"]), ("Reviewed", lambda r: r["reviewed"]), ("Clear ones", lambda r: r["clear"]),
          ("Words missing", lambda r: r["missing"]), ("Possible duplicates", lambda r: r["double"]),
          ("People talking over each other", lambda r: r["over"] or r["into"]), ("All", lambda r: True)]


def moved_text(r):
    """"starts 0.6 s earlier, ends 1.2 s later"."""
    out = []
    for word, old, new in (("starts", r["start"], r["new_start"]), ("ends", r["end"], r["new_end"])):
        if new != old:
            out.append(f"{word} {abs(new - old):.1f} s {'later' if new > old else 'earlier'}")
    return ", ".join(out) or ("the same words are in another line" if r["double"] else "words missing")


def why(r):
    return "Possible duplicate" if r["double"] else "Words missing" if r["missing"] else "Reviewed" if r["reviewed"] else "Runs over someone else" if r["into"] else "Talking over each other" if r["over"] else "Clear" if r["clear"] else "Listen well"


class TidyTimesWindow(QDialog):
    """rows() -> line_times.rows of now; play(start, end); take([row]) -> how many were changed; leave(row); by_hand(row): goes to the line in the editor;
    again(): listens to the whole transcript again. v2.138, desk: what the window needs of the editor to show and add what others say there:
    around(row) -> line_times.around; listen(start, end) (ValueError: why not); listening() -> how that goes; use_words(row, words) -> done; add_line(heard, words, speaker) -> done;
    people() -> [(speaker, name)]."""
    notice_name = "Tidy times"

    def __init__(self, rows, play, take, leave, by_hand, label, fmt_time, again=None, parent=None, desk=None):
        super().__init__(parent); self.desk, self.near, self.asked, self.heard, self.since = desk, [], None, {}, 0.0
        self.read, self.play, self.take, self.leave, self.by_hand, self.label, self.fmt, self.again = rows, play, take, leave, by_hand, label, fmt_time, again
        self.all, self.shown = [], []
        self.setWindowTitle("Tidy times"); from .window_state import fit_screen; fit_screen(self, 1040, 800)
        lay = QVBoxLayout(self)
        tip = QLabel("Lines whose words are heard at another time than the line says. Listen with the new times, then take them or leave the line as it is. Times you set by hand are not listed. "
                     "A Reviewed line only changes when you take that line. Words missing: someone goes on talking there and no line has it, so the line is not made shorter.")
        tip.setWordWrap(True); lay.addWidget(tip)
        top = QHBoxLayout(); top.addWidget(QLabel("Show")); self.group = QComboBox(); top.addWidget(self.group)
        self.count = QLabel(); top.addWidget(self.count); top.addStretch()
        self.all_btn = QPushButton(); self.all_btn.setAutoDefault(False); self.all_btn.clicked.connect(self.take_all); top.addWidget(self.all_btn)
        self.all_btn.setToolTip("Lines not Reviewed yet, nobody else talking there or in the time they gain, the words well heard, and a move of at most 3 seconds. It asks once; one Ctrl+Z in the editor takes it all back.")
        self.dup_btn = QPushButton(); self.dup_btn.setAutoDefault(False); self.dup_btn.clicked.connect(self.duplicates); top.addWidget(self.dup_btn)
        self.dup_btn.setToolTip("Lines that repeat a line they overlap: listen to both and remove one or merge them there first. New times would not put that right.")
        lay.addLayout(top)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Time", "Speaker", "New times", "How sure", "Line"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        head = self.table.horizontalHeader()
        for c, width in enumerate((100, 170, 240, 150)):
            head.resizeSection(c, width)
        head.setSectionResizeMode(4, QHeaderView.Stretch)
        split = QSplitter(Qt.Vertical); split.setChildrenCollapsible(False); split.addWidget(self.table); lay.addWidget(split, 1)
        # ---- v2.138: everybody's lines around the one that is selected
        low = QWidget(); box = QVBoxLayout(low); box.setContentsMargins(0, 0, 0, 0); bar = QHBoxLayout(); bar.addWidget(QLabel("What is said around it")); bar.addStretch()
        self.around_btns = {}
        for name, text, fn, tip in (("play", "▶ This one", self.hear_near, "Plays only the line (or the speech without a line) selected here. A double-click does the same."),
                                    ("all", "▶ All of it", self.hear_around, "Plays from the first to the last line shown here."),
                                    ("go", "Go to it in the editor", self.go_near, "To correct its words, speaker or times there."),
                                    ("listen", "Listen for missing words", self.listen, "Whisper listens again, in several ways, to the speech without a line selected here, or else to the line itself. You choose what is used.")):
            b = QPushButton(text); b.setAutoDefault(False); b.setFocusPolicy(Qt.NoFocus); b.setToolTip(tip); b.clicked.connect(lambda _=False, f=fn: f()); bar.addWidget(b); self.around_btns[name] = b
        box.addLayout(bar)
        self.around = QTableWidget(0, 3); self.around.setHorizontalHeaderLabels(["From – to", "Speaker", "Line"]); self.around.verticalHeader().hide()
        self.around.setEditTriggers(QAbstractItemView.NoEditTriggers); self.around.setSelectionBehavior(QAbstractItemView.SelectRows); self.around.setSelectionMode(QAbstractItemView.SingleSelection)
        self.around.horizontalHeader().resizeSection(0, 200); self.around.horizontalHeader().resizeSection(1, 190); self.around.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.around.cellDoubleClicked.connect(lambda *_: self.hear_near()); self.around.currentCellChanged.connect(lambda *_: self._near_buttons()); box.addWidget(self.around, 1)
        QShortcut(QKeySequence("Space"), self.around, context=Qt.WidgetShortcut, activated=self.hear_near)
        self.offers = QWidget(); self.offers_box = QVBoxLayout(self.offers); self.offers_box.setContentsMargins(0, 0, 0, 0); self.offers.hide(); box.addWidget(self.offers)
        split.addWidget(low); split.setSizes([250, 330]); low.setVisible(desk is not None)
        self.poll = QTimer(self); self.poll.setInterval(300); self.poll.timeout.connect(self._listened)
        self.about = QLabel(); self.about.setWordWrap(True); self.about.setTextFormat(Qt.PlainText); f = self.about.font(); f.setPointSizeF(f.pointSizeF() + 1); self.about.setFont(f)
        self.about.setMinimumHeight(44); self.about.setAlignment(Qt.AlignTop | Qt.AlignLeft); lay.addWidget(self.about)
        row = QHBoxLayout(); self.buttons = {}
        for name, text, fn, tip in (("new", "▶ New times", self.hear, "Space"), ("old", "▶ As it is now", lambda: self.hear(old=True), "O"),
                                    ("take", "✓ Take it", self.take_one, "Enter: the line gets the new times, and the next one is played."),
                                    ("short", "Shorten anyway", self.shorten, "Only where words are missing: gives the line just the part where its own words are heard. For when the rest is noise, or somebody else you do not want a line for."),
                                    ("leave", "Leave it", self.leave_one, "L: the times are right as they are. The line is not listed again."),
                                    ("hand", "Set by hand", self.hand, "H: goes to the line in the editor, where Start here and End here set the times. It stays in this list until its times change.")):
            b = QPushButton(text); b.setAutoDefault(False); b.setFocusPolicy(Qt.NoFocus); b.clicked.connect(lambda _=False, f=fn: f()); b.setToolTip(tip); row.addWidget(b); self.buttons[name] = b
        self.short_tip = self.buttons["short"].toolTip()
        self.next_box = QCheckBox("Play the next one by itself"); self.next_box.setChecked(True); self.next_box.setFocusPolicy(Qt.NoFocus); row.addWidget(self.next_box); row.addStretch()
        if again:
            b = QPushButton("Listen again…"); b.setAutoDefault(False); b.setToolTip("Listens to the whole transcript as it is now: for lines you changed since."); b.clicked.connect(lambda: again()); row.addWidget(b)
        close = QPushButton("Close"); close.setAutoDefault(False); close.clicked.connect(self.close); row.addWidget(close); lay.addLayout(row)
        self.note = tone(QLabel("Space plays the new times · O as it is now · Enter takes them · L leaves it · H by hand"), "dim"); lay.addWidget(self.note)
        for keys, fn in ((("Space",), self.hear), (("O",), lambda: self.hear(old=True)), (("Return", "Enter"), self.take_one), (("L",), self.leave_one), (("H",), self.hand)):
            for k in keys:
                QShortcut(QKeySequence(k), self.table, context=Qt.WidgetShortcut, activated=fn)
        self.table.cellDoubleClicked.connect(lambda *_: self.hear()); self.table.currentCellChanged.connect(lambda *_: self.tell())
        self.group.currentIndexChanged.connect(lambda *_: self.fill())
        self.refresh(first=True)
        from .window_state import remember, separate; remember(self); separate(self)
        from .notices import attach; attach(self)

    def refresh(self, at=0, first=False, stay=None):
        """Read afresh: the editor's lines change while this window is open."""
        self.all = list(self.read()); now = self.group.currentIndex()
        if first:   # the group with work in it
            now = 0 if any(not r["reviewed"] for r in self.all) else 1
        self.group.blockSignals(True); self.group.clear()
        for name, fits in GROUPS:
            self.group.addItem(f"{name} ({sum(1 for r in self.all if fits(r))})")
        self.group.setCurrentIndex(max(0, now)); self.group.blockSignals(False)
        clear = sum(r["clear"] for r in self.all); self.all_btn.setText(f"Take all clear ones ({clear})…"); self.all_btn.setEnabled(clear > 0)
        fits = GROUPS[max(0, self.group.currentIndex())][1]
        double = sum(r["double"] for r in self.all); self.dup_btn.setText(f"Review duplicates ({double})…"); self.dup_btn.setVisible(double > 0 and self.desk is not None)
        self.fill(next((n for n, r in enumerate(r for r in self.all if fits(r)) if r["id"] == stay), at))

    def fill(self, at=0):
        fits = GROUPS[max(0, self.group.currentIndex())][1]
        self.shown = [r for r in self.all if fits(r)]
        self.table.setRowCount(0); self.table.setRowCount(len(self.shown))
        for n, r in enumerate(self.shown):
            for c, text in enumerate((self.fmt(r["start"]), self.label(r["speaker_id"]), moved_text(r), why(r), " ".join(r["text"].split()))):
                self.table.setItem(n, c, QTableWidgetItem(text))
        self.count.setText(f"{len(self.shown)} line(s)")
        if self.shown:
            self.table.setCurrentCell(min(at, len(self.shown) - 1), 0); self.table.setFocus()
        self.tell()

    def row(self):
        n = self.table.currentRow()
        return self.shown[n] if 0 <= n < len(self.shown) else None

    def tell(self):
        r = self.row()
        for b in self.buttons.values():
            b.setEnabled(r is not None)
        if r is not None:
            self.buttons["take"].setEnabled(bool(r["moved"]))
        self.buttons["short"].setVisible(bool(r and (r["missing"] or r["double"]))); self.buttons["short"].setText("New times anyway" if r and r["double"] else "Shorten anyway")
        self.buttons["short"].setToolTip("They are two lines after all: gives this one the times where its words are heard." if r and r["double"] else self.short_tip)
        self._around()
        self.about.setText("Nothing is left in this list." if r is None else
                           f"{self.fmt(r['start'])} – {self.fmt(r['end'])}   →   {self.fmt(r['new_start'])} – {self.fmt(r['new_end'])}\n{' '.join(r['text'].split())}")

    def hear(self, old=False):
        r = self.row()
        if r:
            self.play(r["start"] if old else r["new_start"], r["end"] if old else r["new_end"])

    # ---- v2.138: around it
    def _around(self):
        r = self.row(); self.near = self.desk.around(r) if self.desk and r else []
        if self.asked is None or r is None or self.asked[0]["id"] != r["id"]:
            self._no_offers()
            if r is not None and r["id"] in self.heard and not self.poll.isActive():   # v2.140: heard while you were at another line
                self.asked, got = self.heard.pop(r["id"]); self.show_offers(got)
        self.around.setRowCount(0); self.around.setRowCount(len(self.near))
        for n, x in enumerate(self.near):
            who = self.label(x["speaker_id"]) if x["speaker_id"] else "not known"
            for c, text in enumerate((f"{self.fmt(x['start'])} – {self.fmt(x['end'])}", who if x["id"] else f"perhaps {who}" if x["speaker_id"] else who, x["text"] if x["id"] else "Someone talks here, no line has it")):
                item = QTableWidgetItem(text); f = item.font(); f.setBold(x["me"]); f.setItalic(x["id"] is None); item.setFont(f); self.around.setItem(n, c, item)
        at = next((n for n, x in enumerate(self.near) if x["me"]), -1)
        if at >= 0:
            self.around.setCurrentCell(at, 0); self.around.scrollToItem(self.around.item(at, 0), QAbstractItemView.PositionAtCenter)
        self._near_buttons()

    def _near_row(self):
        n = self.around.currentRow()
        return self.near[n] if 0 <= n < len(self.near) else None

    def _near_buttons(self):
        x = self._near_row(); busy = self.poll.isActive()
        for name, on in (("play", x is not None), ("all", bool(self.near)), ("go", x is not None and x["id"] is not None), ("listen", x is not None and (x["me"] or x["id"] is None) and not busy)):
            self.around_btns[name].setEnabled(on)
        self.around_btns["listen"].setText(f"Listening… {time.monotonic() - self.since:.0f} s" if busy else "Listen for missing words")

    def hear_near(self):
        x = self._near_row()
        if x:
            self.play(x["start"], x["end"])

    def hear_around(self):
        if self.near:
            self.play(min(x["start"] for x in self.near), max(x["end"] for x in self.near))

    def go_near(self):
        x = self._near_row()
        if x and x["id"]:
            self.by_hand(x)

    def listen(self):
        r, x = self.row(), self._near_row()
        if not r or not x or self.poll.isActive():
            return
        a, b = (x["start"], x["end"]) if x["id"] is None else (min(r["start"], r["new_start"]), max(r["end"], r["new_end"]))
        try:
            self.desk.listen(a, max(b, a + 0.5))
        except ValueError as e:
            self.note.setText(str(e)); return
        self._no_offers(); self.asked = (r, a, b); self.note.setText("Whisper is listening…"); self.since = time.monotonic(); self.poll.start(); self._near_buttons(); self._waiting()

    def _waiting(self):
        """v2.140: where the answer will stand, so that it is seen that something is going on (10 to 20 seconds)."""
        self.offers_box.addWidget(tone(QLabel("Whisper is listening to this in several ways: 10 to 20 seconds. What it hears comes here; you can go on meanwhile."), "warn")); self.offers.show()

    def _listened(self):
        on = self.desk.listening() or {}
        if on.get("state") == "on":
            self.note.setText(on.get("text") or "Whisper is listening…"); self._near_buttons(); return
        self.poll.stop(); self._near_buttons()
        if on.get("state") != "done" or self.asked is None:
            self._no_offers(); self.note.setText(on.get("text") or "Stopped."); return
        if not self.row() or self.row()["id"] != self.asked[0]["id"]:
            was = self.asked; self.heard[was[0]["id"]] = (was, on["result"]); self._no_offers()
            self.note.setText(f"Whisper has listened to the line at {self.fmt(was[0]['start'])[:8]}: go back to it to see what it heard."); return
        self.show_offers(on["result"])

    def _no_offers(self):
        self.asked = None if not self.poll.isActive() else self.asked
        while self.offers_box.count():
            w = self.offers_box.takeAt(0).widget()
            w.hide(); w.deleteLater()
        self.offers.hide()

    def show_offers(self, heard):
        """Other words for this line, and words that no line has: each can be corrected before it is used."""
        r, a, b = self.asked; asked = self.asked; self._no_offers(); self.asked = asked
        words = [t for x in heard["lines"] if x["id"] == r["id"] for t in x["now"]][:3]; new = [h for h in heard["new"] if h["end"] > a - 1 and h["start"] < b + 1][:4]
        if words:   # a rough piece of the line itself says the same again
            new = [h for h in new if not (h.get("rough") and r["start"] <= (h["start"] + h["end"]) / 2 <= r["end"])]
        for n, t in enumerate(words):
            self._offer("Other words for this line:" if not n else "or:", t, None, "Use these words", lambda text, _who: self.desk.use_words(r, text))
        for h in new:
            inside = r["start"] <= (h["start"] + h["end"]) / 2 <= r["end"]
            who = r["speaker_id"] if inside else next((x["speaker_id"] for x in self.near if x["id"] is None and x["start"] < h["end"] and x["end"] > h["start"]), "")
            self._offer(f"No line yet, {self.fmt(h['start'])}:", h["text"], who, "Add as a line", lambda text, sid, h=h: self.desk.add_line(h, text, sid))
        self.offers.setVisible(bool(words or new)); result("Tidy times: listened again", f"{len(words)} other words", f"{len(new)} with no line")
        self.note.setText("Correct the words here if needed, then use them. Nothing changes before that." if words or new else "Whisper heard nothing else there.")

    def _offer(self, title, text, who, button, use):
        w = QWidget(); row = QHBoxLayout(w); row.setContentsMargins(0, 0, 0, 0); row.addWidget(QLabel(title)); people = None
        if who is not None:
            people = QComboBox()
            for sid, name in [("", "Who says it?"), *self.desk.people()]:
                people.addItem(name, sid)
            people.setCurrentIndex(max(0, people.findData(who))); people.setToolTip("A guess: Whisper does not know who talks. Listen and choose."); row.addWidget(people)
        words = QLineEdit(text); words.setCursorPosition(0); row.addWidget(words, 1)
        b = QPushButton(button); b.setAutoDefault(False); row.addWidget(b); self.offers_box.addWidget(w)

        def go():
            if not words.text().strip():
                return
            done = use(words.text().strip(), people.currentData() if people else "")
            result("Tidy times: missing words", button, "done" if done else "not changed")
            keep = self.asked[0]["id"] if self.asked else None; w.hide(); self.refresh(self.table.currentRow(), stay=keep)
            self.note.setText("Done. Ctrl+Z in the editor takes it back." if done else "Not changed: the line is not the same any more, or those words are there already.")
        b.clicked.connect(lambda: go())

    def duplicates(self):
        """Review duplicates, on the selected line when it is one."""
        r = self.row(); at = r if r and r["double"] else next((x for x in self.all if x["double"]), None)
        if at:
            result("Tidy times: to Review duplicates"); self.desk.duplicates(at["id"])

    def shorten(self):
        r = self.row()
        if r and (r["missing"] or r["double"]):
            n = self.take([dict(r, new_start=r["short"][0], new_end=r["short"][1])]); result("Tidy times: new times anyway" if r["double"] else "Tidy times: shortened anyway", f"changed={n}"); self._on(self.table.currentRow())

    def _on(self, at):
        self.refresh(at)
        if self.row() and self.next_box.isChecked():
            self.hear()

    def take_one(self):
        r = self.row()
        if r and not r["moved"]:
            self.note.setText("This line repeats another: Review duplicates… first, or New times anyway when they are two lines." if r["double"] else
                              "There is no new time for this line, only words missing: Listen for missing words, or L to leave it.")
        elif r:
            n = self.take([r]); result("Tidy times: taken", why(r), r["moved"], f"changed={n}")
            if not n:
                self.note.setText("Not changed: this line is not the same any more.")
            self._on(self.table.currentRow())

    def leave_one(self):
        r = self.row()
        if r:
            self.leave(r); result("Tidy times: left as it is", why(r), r["moved"]); self._on(self.table.currentRow())

    def hand(self):
        r = self.row()
        if r:
            result("Tidy times: by hand", why(r)); self.by_hand(r)

    def take_all(self):
        clear = [r for r in self.all if r["clear"]]
        if not clear or QMessageBox.question(self, "Tidy times", f"Give {len(clear)} line(s) their new times?\n\nNone of them is Reviewed, and nobody talks over them. When this was measured against times "
                                             "set by hand, about 9 in 10 of the new times were nearer than the old ones. One Ctrl+Z in the editor takes them all back.",
                                             QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        n = self.take(clear); result("Tidy times: all clear ones", f"changed={n}")
        self.note.setText(f"{n} line(s) changed."); self.refresh()
