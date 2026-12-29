"""v2.137: Transcript → Tidy times…: the lines whose start or end looks wrong (line_times), to listen to one at a time or to take the clear ones together.
Nothing is changed before you press Take it (or Take all clear ones, which asks once and never touches a Reviewed line)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from .activity_log import result
from .theme import tone

GROUPS = [("Not Reviewed yet", lambda r: not r["reviewed"]), ("Reviewed", lambda r: r["reviewed"]), ("Clear ones", lambda r: r["clear"]),
          ("People talking over each other", lambda r: r["over"]), ("All", lambda r: True)]


def moved_text(r):
    """"starts 0.6 s earlier, ends 1.2 s later"."""
    out = []
    for word, old, new in (("starts", r["start"], r["new_start"]), ("ends", r["end"], r["new_end"])):
        if new != old:
            out.append(f"{word} {abs(new - old):.1f} s {'later' if new > old else 'earlier'}")
    return ", ".join(out)


def why(r):
    return "Reviewed" if r["reviewed"] else "Talking over each other" if r["over"] else "Clear" if r["clear"] else "Listen well"


class TidyTimesWindow(QDialog):
    """rows() -> line_times.rows of now; play(start, end); take([row]) -> how many were changed; leave(row); by_hand(row): goes to the line in the editor;
    again(): listens to the whole transcript again."""
    notice_name = "Tidy times"

    def __init__(self, rows, play, take, leave, by_hand, label, fmt_time, again=None, parent=None):
        super().__init__(parent)
        self.read, self.play, self.take, self.leave, self.by_hand, self.label, self.fmt, self.again = rows, play, take, leave, by_hand, label, fmt_time, again
        self.all, self.shown = [], []
        self.setWindowTitle("Tidy times"); from .window_state import fit_screen; fit_screen(self, 1000, 680)
        lay = QVBoxLayout(self)
        tip = QLabel("Lines whose words are heard at another time than the line says. Listen with the new times, then take them or leave the line as it is. Times you set by hand are not listed. "
                     "A Reviewed line only changes when you take that line.")
        tip.setWordWrap(True); lay.addWidget(tip)
        top = QHBoxLayout(); top.addWidget(QLabel("Show")); self.group = QComboBox(); top.addWidget(self.group)
        self.count = QLabel(); top.addWidget(self.count); top.addStretch()
        self.all_btn = QPushButton(); self.all_btn.setAutoDefault(False); self.all_btn.clicked.connect(self.take_all); top.addWidget(self.all_btn)
        self.all_btn.setToolTip("Lines not Reviewed yet, nobody else talking, the words well heard, and a move of at most 2 seconds. It asks once; one Ctrl+Z in the editor takes it all back.")
        lay.addLayout(top)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Time", "Speaker", "New times", "How sure", "Line"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        head = self.table.horizontalHeader()
        for c, width in enumerate((100, 170, 240, 150)):
            head.resizeSection(c, width)
        head.setSectionResizeMode(4, QHeaderView.Stretch); lay.addWidget(self.table, 1)
        self.about = QLabel(); self.about.setWordWrap(True); self.about.setTextFormat(Qt.PlainText); f = self.about.font(); f.setPointSizeF(f.pointSizeF() + 1); self.about.setFont(f)
        self.about.setMinimumHeight(64); self.about.setAlignment(Qt.AlignTop | Qt.AlignLeft); lay.addWidget(self.about)
        row = QHBoxLayout(); self.buttons = {}
        for name, text, fn, tip in (("new", "▶ New times", self.hear, "Space"), ("old", "▶ As it is now", lambda: self.hear(old=True), "O"),
                                    ("take", "✓ Take it", self.take_one, "Enter: the line gets the new times, and the next one is played."),
                                    ("leave", "Leave it", self.leave_one, "L: the times are right as they are. The line is not listed again."),
                                    ("hand", "Set by hand", self.hand, "H: goes to the line in the editor, where Start here and End here set the times. It stays in this list until its times change.")):
            b = QPushButton(text); b.setAutoDefault(False); b.setFocusPolicy(Qt.NoFocus); b.clicked.connect(lambda _=False, f=fn: f()); b.setToolTip(tip); row.addWidget(b); self.buttons[name] = b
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

    def refresh(self, at=0, first=False):
        """Read afresh: the editor's lines change while this window is open."""
        self.all = list(self.read()); now = self.group.currentIndex()
        if first:   # the group with work in it
            now = 0 if any(not r["reviewed"] for r in self.all) else 1
        self.group.blockSignals(True); self.group.clear()
        for name, fits in GROUPS:
            self.group.addItem(f"{name} ({sum(1 for r in self.all if fits(r))})")
        self.group.setCurrentIndex(max(0, now)); self.group.blockSignals(False)
        clear = sum(r["clear"] for r in self.all); self.all_btn.setText(f"Take all clear ones ({clear})…"); self.all_btn.setEnabled(clear > 0)
        self.fill(at)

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
        self.about.setText("Nothing is left in this list." if r is None else
                           f"{self.fmt(r['start'])} – {self.fmt(r['end'])}   →   {self.fmt(r['new_start'])} – {self.fmt(r['new_end'])}\n{' '.join(r['text'].split())}")

    def hear(self, old=False):
        r = self.row()
        if r:
            self.play(r["start"] if old else r["new_start"], r["end"] if old else r["new_end"])

    def _on(self, at):
        self.refresh(at)
        if self.row() and self.next_box.isChecked():
            self.hear()

    def take_one(self):
        r = self.row()
        if r:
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
