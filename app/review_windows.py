"""Review windows (v2.64): possible duplicates side by side, Unknown speakers' lines, and the session timeline strip of
the roll finder. Nothing here changes the transcript: the windows return your choices and the editor applies them
(after asking, with Undo)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QPushButton, QDialogButtonBox, QWidget, QListWidget,
                               QListWidgetItem, QCheckBox, QSplitter)

KEEP, REMOVE_A, REMOVE_B = "keep", "a", "b"
REMOVE_A_SPAN, REMOVE_B_SPAN = "a+", "b+"   # v2.64.1: remove one, the other takes both lines' times


def _finish(dlg):
    from .window_state import remember
    from .notices import attach
    remember(dlg); attach(dlg)


class DuplicateReviewDialog(QDialog):
    """Each possible duplicate pair side by side with ▶ for each line; Keep both (the start), Remove A or Remove B.
    removals() -> edit ids to remove."""

    def __init__(self, segments, pairs, speaker_label, fmt_time, play=None, parent=None):
        super().__init__(parent)
        self.segments, self.pairs, self.play = segments, pairs, play
        self.setWindowTitle(f"Review possible duplicates ({len(pairs)})")
        self.resize(1200, 640)
        lay = QVBoxLayout(self)
        tip = QLabel("Lines that overlap in time and repeat each other. Listen with ▶, then choose where one is a leftover: "
                     "“Remove A” takes A out and B keeps its own times; “Remove A, B takes both times” also stretches B over "
                     "A's start and end (when B was cut short). Every row starts on Keep both. Nothing changes until you press "
                     "Apply and say yes (Ctrl+Z in the editor undoes it). This window does not block the editor.")
        tip.setWordWrap(True); lay.addWidget(tip)
        heads = ["Time", "▶ A", "Line A", "▶ B", "Line B", "Choice", "Hint"]
        self.table = QTableWidget(len(pairs), len(heads)); self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setWordWrap(True)
        h = self.table.horizontalHeader()
        for c in (0, 1, 3, 5, 6):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(4, QHeaderView.Stretch)

        def text(s):
            return (f"[{speaker_label(s.get('speaker_id') or '') or 'no speaker'}"
                    f"{' · Reviewed' if s.get('speaker_confirmed') else ''}] {str(s.get('text') or '').strip()}")
        for r, (i, j, hint) in enumerate(pairs):
            a, b = segments[i], segments[j]
            self.table.setItem(r, 0, QTableWidgetItem(fmt_time(float(a["start"]))[:8]))
            for col, s in ((1, a), (3, b)):
                btn = QPushButton("▶"); btn.setEnabled(play is not None)
                btn.clicked.connect(lambda _=False, s=s: self.play and self.play(float(s["start"]), float(s["end"])))
                self.table.setCellWidget(r, col, btn)
            self.table.setItem(r, 2, QTableWidgetItem(text(a))); self.table.setItem(r, 4, QTableWidgetItem(text(b)))
            c = QComboBox(); c.addItem("Keep both", KEEP); c.addItem("Remove A", REMOVE_A); c.addItem("Remove B", REMOVE_B)
            c.addItem("Remove A, B takes both times", REMOVE_A_SPAN); c.addItem("Remove B, A takes both times", REMOVE_B_SPAN)
            self.table.setCellWidget(r, 5, c)
            self.table.setItem(r, 6, QTableWidgetItem(hint))
        self._fit = False
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        sugg = QPushButton("Use the hints (remove the line that only repeats)")
        sugg.setToolTip("Sets Remove A / Remove B where the hint says one line only repeats the other (never a Reviewed line).")
        sugg.clicked.connect(self._use_hints)
        keep = QPushButton("Keep all"); keep.clicked.connect(lambda: [self._combo(r).setCurrentIndex(0) for r in range(len(pairs))])
        row.addWidget(sugg); row.addWidget(keep); row.addStretch(); lay.addLayout(row)
        b = QDialogButtonBox(QDialogButtonBox.Cancel)
        apply = b.addButton("Apply…", QDialogButtonBox.AcceptRole)
        apply.clicked.connect(self.accept); b.rejected.connect(self.reject); lay.addWidget(b)
        _finish(self)

    def showEvent(self, e):
        super().showEvent(e)
        self.table.resizeRowsToContents()   # measured once the columns have their width

    def _combo(self, r):
        return self.table.cellWidget(r, 5)

    def _use_hints(self):
        for r, (_i, _j, hint) in enumerate(self.pairs):
            if hint == "B only repeats A":
                self._combo(r).setCurrentIndex(2)
            elif hint == "A only repeats B":
                self._combo(r).setCurrentIndex(1)

    def removals(self):
        out = []
        for r, (i, j, _h) in enumerate(self.pairs):
            ch = self._combo(r).currentData()
            if ch in (REMOVE_A, REMOVE_A_SPAN):
                out.append(self.segments[i].get("_edit_id"))
            elif ch in (REMOVE_B, REMOVE_B_SPAN):
                out.append(self.segments[j].get("_edit_id"))
        return [x for x in dict.fromkeys(out) if x]

    def stretches(self):
        """v2.64.1: {kept edit id: (start, end)}: the line kept takes both lines' times."""
        out = {}
        for r, (i, j, _h) in enumerate(self.pairs):
            ch = self._combo(r).currentData()
            if ch not in (REMOVE_A_SPAN, REMOVE_B_SPAN):
                continue
            gone, kept = (self.segments[i], self.segments[j]) if ch == REMOVE_A_SPAN else (self.segments[j], self.segments[i])
            k = kept.get("_edit_id")
            a, b = out.get(k, (float(kept["start"]), float(kept["end"])))
            out[k] = (min(a, float(gone["start"])), max(b, float(gone["end"])))
        return out


class UnknownSpeakersDialog(QDialog):
    """The lines of each speaker with no player set (and of lines with no speaker): listen and give each line, or all
    shown, to a speaker. changes() -> {edit_id: speaker_id}; tick_reviewed() -> tick Reviewed on the lines changed."""

    NONE = "__none__"

    def __init__(self, segments, speaker_ids, unknown_ids, speaker_label, fmt_time, play=None, parent=None):
        super().__init__(parent)
        self.segments, self.speaker_ids, self.play, self.label, self.fmt = segments, list(speaker_ids), play, speaker_label, fmt_time
        self._changes = {}
        self.setWindowTitle("Unknown speakers")
        self.resize(1150, 680)
        lay = QVBoxLayout(self)
        tip = QLabel("Speakers with no player set, and lines with no speaker. Pick one on the left, listen to its lines and give "
                     "them to the right speaker: one by one in the list, or all shown with the button. Reviewed lines are only "
                     "changed one by one. Nothing changes until you press Apply.")
        tip.setWordWrap(True); lay.addWidget(tip)
        split = QSplitter(Qt.Horizontal)
        self.who = QListWidget()
        groups = list(unknown_ids) + ([self.NONE] if any(not (s.get("speaker_id") or "") for s in segments) else [])
        for sid in groups:
            n = sum(1 for s in segments if (s.get("speaker_id") or "") == ("" if sid == self.NONE else sid))
            it = QListWidgetItem(f"{'no speaker' if sid == self.NONE else speaker_label(sid)} · {n} line(s)")
            it.setData(Qt.UserRole, sid); self.who.addItem(it)
        split.addWidget(self.who)
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(0, 0, 0, 0)
        heads = ["Time", "▶", "Line", "Reviewed", "Give to"]
        self.table = QTableWidget(0, len(heads)); self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setWordWrap(True)
        h = self.table.horizontalHeader()
        for c in (0, 1, 3, 4):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        rl.addWidget(self.table, 1)
        bulk = QHBoxLayout()
        self.bulk_to = QComboBox()
        for sid in self.speaker_ids:
            self.bulk_to.addItem(speaker_label(sid), sid)
        give = QPushButton("Give all shown (not Reviewed) to"); give.clicked.connect(self._give_all)
        bulk.addWidget(give); bulk.addWidget(self.bulk_to, 1); rl.addLayout(bulk)
        split.addWidget(right); split.setSizes([260, 880])
        lay.addWidget(split, 1)
        self.review_box = QCheckBox("Tick Reviewed on the lines I give a speaker (you listened to them)")
        lay.addWidget(self.review_box)
        b = QDialogButtonBox(QDialogButtonBox.Cancel)
        apply = b.addButton("Apply…", QDialogButtonBox.AcceptRole)
        apply.clicked.connect(self.accept); b.rejected.connect(self.reject); lay.addWidget(b)
        self.who.currentRowChanged.connect(self._show)
        if self.who.count():
            self.who.setCurrentRow(0)
        _finish(self)

    def _lines(self):
        it = self.who.currentItem()
        if it is None:
            return []
        sid = it.data(Qt.UserRole)
        want = "" if sid == self.NONE else sid
        return [s for s in self.segments if (s.get("speaker_id") or "") == want]

    def _show(self, *_):
        lines = self._lines()
        self.table.setRowCount(len(lines))
        for r, s in enumerate(lines):
            self.table.setItem(r, 0, QTableWidgetItem(self.fmt(float(s["start"]))[:8]))
            btn = QPushButton("▶"); btn.setEnabled(self.play is not None)
            btn.clicked.connect(lambda _=False, s=s: self.play and self.play(float(s["start"]), float(s["end"])))
            self.table.setCellWidget(r, 1, btn)
            self.table.setItem(r, 2, QTableWidgetItem(str(s.get("text") or "").strip()))
            self.table.setItem(r, 3, QTableWidgetItem("Reviewed" if s.get("speaker_confirmed") else ""))
            c = QComboBox(); c.addItem("keep", "")
            for sid in self.speaker_ids:
                c.addItem(self.label(sid), sid)
            eid = s.get("_edit_id")
            if self._changes.get(eid):
                c.setCurrentIndex(max(0, c.findData(self._changes[eid])))
            c.currentIndexChanged.connect(lambda _i, c=c, eid=eid: self._set(eid, c.currentData()))
            self.table.setCellWidget(r, 4, c)
        self.table.resizeRowsToContents()

    def _set(self, eid, sid):
        if sid:
            self._changes[eid] = sid
        else:
            self._changes.pop(eid, None)

    def _give_all(self):
        sid = self.bulk_to.currentData()
        for s in self._lines():
            if not s.get("speaker_confirmed"):
                self._changes[s.get("_edit_id")] = sid
        self._show()

    def changes(self):
        return {k: v for k, v in self._changes.items() if k and v}

    def tick_reviewed(self):
        return self.review_box.isChecked()


class SessionTimeline(QWidget):
    """The roll finder's strip across the session: fights (red band), stretches checked with no rolls (green band),
    rolls (grey ticks; green when ticked ✓, orange with a flag). Click to jump: clicked(time)."""

    clicked = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.length, self.fights, self.covered, self.marks = 1.0, [], [], []
        self.setMinimumHeight(18); self.setMaximumHeight(18)
        self.setToolTip("The whole session: red = fights, green band = checked with no rolls, ticks = rolls (green ✓ ticked, "
                        "orange = a flag to check). Click to go there.")

    def set_data(self, length, fights, covered, marks):
        self.length = max(1.0, float(length or 1.0))
        self.fights, self.covered, self.marks = list(fights), list(covered), list(marks)
        self.update()

    def _x(self, t):
        return int(max(0.0, min(1.0, float(t) / self.length)) * (self.width() - 1))

    def paintEvent(self, _e):
        p = QPainter(self)
        h = self.height()
        p.fillRect(0, 0, self.width(), h, QColor(120, 120, 120, 40))
        for a, b in self.fights:
            p.fillRect(self._x(a), 0, max(2, self._x(b) - self._x(a)), h, QColor(200, 60, 60, 90))
        for a, b in self.covered:
            p.fillRect(self._x(a), h - 5, max(2, self._x(b) - self._x(a)), 5, QColor(60, 170, 80, 160))
        colours = {"ticked": QColor(40, 150, 60), "flag": QColor(230, 140, 20), "": QColor(110, 110, 110)}
        for t, kind in self.marks:
            p.setPen(colours.get(kind, colours[""]))
            x = self._x(t)
            p.drawLine(x, 2, x, h - 7)
        p.end()

    def mousePressEvent(self, e):
        x = e.position().x() if hasattr(e, "position") else e.x()
        self.clicked.emit(self.length * max(0.0, min(1.0, x / max(1, self.width() - 1))))
