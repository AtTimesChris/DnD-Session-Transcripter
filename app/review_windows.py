"""Review windows (v2.64): possible duplicates side by side, Unknown speakers' lines, and the session timeline strip of
the roll finder. Nothing here changes the transcript: the windows return your choices and the editor applies them
(after asking, with Undo)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QPushButton, QDialogButtonBox, QWidget, QListWidget,
                               QListWidgetItem, QCheckBox, QSplitter)

KEEP, REMOVE_A, REMOVE_B = "keep", "a", "b"


def _finish(dlg):
    from .window_state import remember
    from .notices import attach
    remember(dlg); attach(dlg)


class DuplicateReviewDialog(QDialog):
    """v2.64 / v2.64.2: possible duplicates, one row per line A with every line it repeats (B), ▶ for each. Two lists per
    row: Remove (Keep both / Remove A / Remove B) and the kept line's times (own / earlier start / later end / both /
    line up by words). removals() -> edit ids to remove; new_times() -> {edit id: (start, end)} (the editor checks them
    against the lines around them before applying)."""

    TIMES = [("Own times", "own"), ("Take the earlier start", "start"), ("Take the later end", "end"),
             ("Take both (widest)", "both"), ("Line up by words", "words")]

    def __init__(self, segments, pairs, speaker_label, fmt_time, play=None, parent=None):
        super().__init__(parent)
        from .dedupe import group_pairs
        self.segments, self.play = segments, play
        self.groups = group_pairs(segments, pairs)
        self.setWindowTitle(f"Review possible duplicates ({len(self.groups)})")
        self.resize(1300, 680)
        lay = QVBoxLayout(self)
        tip = QLabel("One row per line A with the lines it repeats (B). Listen with ▶, then choose what to remove and the kept "
                     "line's times: own (nothing changes), the earlier start, the later end, both, or line up by words (each "
                     "kept line takes the times of its own words in the removed line). Every row starts on Keep both. A time "
                     "that would push a line over its neighbours is refused when applying. This window does not block the "
                     "editor; Ctrl+Z undoes the change.")
        tip.setWordWrap(True); lay.addWidget(tip)
        heads = ["Time", "▶ A", "Line A", "Line(s) B", "Remove", "Kept line's times", "Hint"]
        self.table = QTableWidget(len(self.groups), len(heads)); self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setWordWrap(True)
        self.table.setAlternatingRowColors(True)   # v2.65: rows easier to follow across the wide window
        h = self.table.horizontalHeader()
        for c in (0, 1, 4, 5, 6):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.Stretch)

        def text(s):
            return (f"[{speaker_label(s.get('speaker_id') or '') or 'no speaker'}"
                    f"{' · Reviewed' if s.get('speaker_confirmed') else ''}] {str(s.get('text') or '').strip()}")

        def player(s):
            btn = QPushButton("▶"); btn.setEnabled(play is not None); btn.setMaximumWidth(34)
            btn.clicked.connect(lambda _=False, s=s: self.play and self.play(float(s["start"]), float(s["end"])))
            return btn
        for r, g in enumerate(self.groups):
            a = segments[g["main"]]
            self.table.setItem(r, 0, QTableWidgetItem(fmt_time(float(a["start"]))[:8]))
            self.table.setCellWidget(r, 1, player(a))
            self.table.setItem(r, 2, QTableWidgetItem(text(a)))
            box = QWidget(); bl = QVBoxLayout(box); bl.setContentsMargins(0, 0, 0, 0); bl.setSpacing(1)
            for k in g["partners"]:
                line = QWidget(); hl = QHBoxLayout(line); hl.setContentsMargins(0, 0, 0, 0)
                lab = QLabel(text(segments[k])); lab.setWordWrap(True)
                hl.addWidget(player(segments[k])); hl.addWidget(lab, 1); bl.addWidget(line)
            self.table.setCellWidget(r, 3, box)
            rem = QComboBox(); rem.addItem("Keep both", KEEP); rem.addItem("Remove A", REMOVE_A)
            rem.addItem("Remove B" if len(g["partners"]) == 1 else f"Remove the {len(g['partners'])} B lines", REMOVE_B)
            rem.currentIndexChanged.connect(self._count)
            self.table.setCellWidget(r, 4, rem)
            tm = QComboBox()
            for label, v in self.TIMES:
                if v == "words" and not (a.get("words") or any(segments[k].get("words") for k in g["partners"])):
                    continue
                tm.addItem(label, v)
            tm.setToolTip("Only used when one side is removed. Several B lines kept: the first takes the earlier start, "
                          "the last the later end.")
            self.table.setCellWidget(r, 5, tm)
            self.table.setItem(r, 6, QTableWidgetItem(g.get("hint") or ""))
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        sugg = QPushButton("Use the hints")
        sugg.setToolTip("Remove A where one line repeats several split lines, or where one line only repeats the other "
                        "(never a Reviewed line on its own).")
        sugg.clicked.connect(self._use_hints)
        keep = QPushButton("Keep all"); keep.clicked.connect(lambda: [self._rem(r).setCurrentIndex(0) for r in range(len(self.groups))])
        self.count_label = QLabel()   # v2.65: how many rows are set to remove, kept up to date
        row.addWidget(sugg); row.addWidget(keep); row.addStretch(); row.addWidget(self.count_label); lay.addLayout(row)
        b = QDialogButtonBox(QDialogButtonBox.Cancel)
        apply = b.addButton("Apply…", QDialogButtonBox.AcceptRole)
        apply.clicked.connect(self.accept); b.rejected.connect(self.reject); lay.addWidget(b)
        self._count()
        _finish(self)

    def _count(self, *_):
        n = sum(1 for r in range(len(self.groups)) if self._rem(r) is not None and self._rem(r).currentData() != KEEP)
        self.count_label.setText(f"{n} of {len(self.groups)} row(s) set to remove a line · {len(self.removals())} line(s) in all")

    def showEvent(self, e):
        super().showEvent(e)
        self.table.resizeRowsToContents()   # measured once the columns have their width

    def _rem(self, r):
        return self.table.cellWidget(r, 4)

    def _times(self, r):
        return self.table.cellWidget(r, 5)

    def _use_hints(self):
        for r, g in enumerate(self.groups):
            hint = g.get("hint") or ""
            if len(g["partners"]) > 1 or hint == "A only repeats B":
                self._rem(r).setCurrentIndex(1)
                if len(g["partners"]) > 1 and self._times(r).findData("words") >= 0:
                    self._times(r).setCurrentIndex(self._times(r).findData("words"))
            elif hint == "B only repeats A":
                self._rem(r).setCurrentIndex(2)

    def removals(self):
        out = []
        for r, g in enumerate(self.groups):
            ch = self._rem(r).currentData()
            if ch == REMOVE_A:
                out.append(self.segments[g["main"]].get("_edit_id"))
            elif ch == REMOVE_B:
                out += [self.segments[k].get("_edit_id") for k in g["partners"]]
        return [x for x in dict.fromkeys(out) if x]

    def new_times(self):
        from .dedupe import line_up_by_words, span_times
        out = {}
        for r, g in enumerate(self.groups):
            ch, opt = self._rem(r).currentData(), self._times(r).currentData()
            if ch == KEEP or opt in (None, "own"):
                continue
            a = self.segments[g["main"]]
            bs = [self.segments[k] for k in g["partners"]]
            if ch == REMOVE_A:
                if opt == "words":
                    out.update(line_up_by_words(a, bs))
                elif len(bs) == 1:
                    out[bs[0].get("_edit_id")] = span_times(bs[0], [a], opt)
                else:
                    first, last = bs[0], bs[-1]
                    if opt in ("start", "both"):
                        out[first.get("_edit_id")] = (min(float(first["start"]), float(a["start"])), float(first["end"]))
                    if opt in ("end", "both"):
                        s0 = out.get(last.get("_edit_id"), (float(last["start"]), float(last["end"])))[0]
                        out[last.get("_edit_id")] = (s0, max(float(last["end"]), float(a["end"])))
            else:   # B removed: A takes their times
                if opt == "words":
                    if len(bs) == 1:
                        out.update(line_up_by_words(bs[0], [a]))
                else:
                    out[a.get("_edit_id")] = span_times(a, bs, opt)
        return out

    def stretches(self):   # v2.64.1 name, kept for callers
        return self.new_times()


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
        # v2.75: the speaker who talks longest first (most of the work is there), with the time shown
        from .talk_time import by_speaker, minutes_text
        self._talk = by_speaker(segments)
        groups.sort(key=lambda sid: -self._talk.get("" if sid == self.NONE else sid, (0.0, 0))[0])
        for sid in groups:
            n = sum(1 for s in segments if (s.get("speaker_id") or "") == ("" if sid == self.NONE else sid))
            it = QListWidgetItem(f"{'no speaker' if sid == self.NONE else speaker_label(sid)} · {n} line(s) · "
                                 f"{minutes_text(self._talk.get('' if sid == self.NONE else sid, (0.0, 0))[0])}")
            it.setData(Qt.UserRole, sid); self.who.addItem(it)
        split.addWidget(self.who)
        right = QWidget(); rl = QVBoxLayout(right); rl.setContentsMargins(0, 0, 0, 0)
        heads = ["Time", "▶", "Line", "Reviewed", "Give to"]
        self.table = QTableWidget(0, len(heads)); self.table.setHorizontalHeaderLabels(heads)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setWordWrap(True)
        self.table.setAlternatingRowColors(True)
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
        sample = QPushButton("▶ Play a sample"); sample.setEnabled(play is not None)
        sample.setToolTip("Play three of this speaker's lines one after another (a few seconds each), to recognise the voice.")
        sample.clicked.connect(self._play_sample)
        bulk.addWidget(sample); bulk.addWidget(give); bulk.addWidget(self.bulk_to, 1); rl.addLayout(bulk)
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
        self._count()

    def _count(self):
        """v2.65: each speaker in the list shows how many of its lines you have given someone."""
        from .talk_time import minutes_text
        for i in range(self.who.count()):
            it = self.who.item(i)
            sid = it.data(Qt.UserRole)
            want = "" if sid == self.NONE else sid
            lines = [s for s in self.segments if (s.get("speaker_id") or "") == want]
            given = sum(1 for s in lines if self._changes.get(s.get("_edit_id")))
            name = "no speaker" if sid == self.NONE else self.label(sid)
            secs = getattr(self, "_talk", {}).get(want, (0.0, 0))[0]
            it.setText(f"{name} · {len(lines)} line(s) · {minutes_text(secs)}" + (f" · {given} given" if given else ""))

    def _play_sample(self):
        """v2.65: three lines of the selected speaker, spread over the session, played one after another (up to 4 s each)."""
        from PySide6.QtCore import QTimer
        lines = [s for s in self._lines() if float(s["end"]) > float(s["start"])]
        if not lines or self.play is None:
            return
        pick = [lines[0], lines[len(lines) // 2], lines[-1]] if len(lines) >= 3 else lines
        pick = list({id(s): s for s in pick}.values())
        delay = 0
        for s in pick:
            a = float(s["start"]); b = min(float(s["end"]), a + 4.0)
            QTimer.singleShot(int(delay * 1000), lambda a=a, b=b: self.play(a, b))
            delay += (b - a) + 0.4

    def _give_all(self):
        sid = self.bulk_to.currentData()
        for s in self._lines():
            if not s.get("speaker_confirmed"):
                self._changes[s.get("_edit_id")] = sid
        self._show()
        self._count()

    def changes(self):
        return {k: v for k, v in self._changes.items() if k and v}

    def tick_reviewed(self):
        return self.review_box.isChecked()


class VoiceMatchDialog(QDialog):
    """v2.82 (B1): the lines whose voice says someone else than their speaker now. choose(sure) -> line_voice.changes() for
    that score. changes() -> {edit_id: (speaker id now, new speaker id)} of the ticked lines shown."""

    LEVELS = [("90% sure or more (recommended)", 0.90), ("80% sure or more", 0.80), ("60% sure or more", 0.60)]

    def __init__(self, choose, summary, label, fmt_time, play=None, parent=None):
        super().__init__(parent)
        self.choose, self.label, self.fmt, self.play = choose, label, fmt_time, play
        self.setWindowTitle("Match voices"); self.resize(1000, 640)
        lay = QVBoxLayout(self)
        tip = QLabel(summary + " Below are the lines that would get another speaker. Untick a line to leave it as it is; Space or a "
                     "double-click plays it. Reviewed lines are never changed, the lines are not ticked Reviewed, and one Ctrl+Z "
                     "undoes it all. Nothing changes until you press Apply.")
        tip.setWordWrap(True); lay.addWidget(tip)
        top = QHBoxLayout(); top.addWidget(QLabel("Change lines the voice is"))
        self.level = QComboBox()
        for text, value in self.LEVELS:
            self.level.addItem(text, value)
        self.level.setToolTip("How sure the voice match must be. On a Reviewed session the lines changed at 90% were right about 9 times in "
                              "10. The lower the score, the more lines are changed and the more of them are wrong.")
        self.level.currentIndexChanged.connect(self._fill)
        self.count = QLabel(); top.addWidget(self.level); top.addWidget(self.count); top.addStretch(); lay.addLayout(top)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Time", "Speaker now", "By voice", "Sure", "Line"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        h = self.table.horizontalHeader()
        for c, width in ((0, 100), (1, 190), (2, 130), (3, 60)):   # fixed start widths: measuring thousands of rows is slow
            h.resizeSection(c, width)
        h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._play(r)); lay.addWidget(self.table, 1)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Space"), self.table, activated=lambda: self._play(self.table.currentRow()))
        b = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.apply_btn = b.addButton("Apply to the ticked lines", QDialogButtonBox.AcceptRole)
        self.apply_btn.clicked.connect(self.accept); b.rejected.connect(self.reject); lay.addWidget(b)
        self.rows = []
        self._fill()
        _finish(self)

    def _fill(self, *_):
        self.rows = self.choose(self.level.currentData())
        self.table.setRowCount(len(self.rows))
        for r, c in enumerate(self.rows):
            tick = QTableWidgetItem(self.fmt(c["start"])[:8])
            tick.setFlags(tick.flags() | Qt.ItemIsUserCheckable); tick.setCheckState(Qt.Checked)
            self.table.setItem(r, 0, tick)
            for k, v in enumerate((self.label(c["was"]) if c["was"] else "no speaker", c["person"], f"{int(100 * c['score'])}%", c["text"]), 1):
                self.table.setItem(r, k, QTableWidgetItem(v))
        self.count.setText(f"{len(self.rows)} line(s)")
        self.apply_btn.setEnabled(bool(self.rows))

    def _play(self, r):
        if self.play is not None and 0 <= r < len(self.rows):
            self.play(self.rows[r]["start"], self.rows[r]["end"])

    def changes(self):
        return {c["edit_id"]: (c["was"], c["to"]) for r, c in enumerate(self.rows) if self.table.item(r, 0).checkState() == Qt.Checked}


class SessionTimeline(QWidget):
    """The roll finder's strip across the session: fights (red band), stretches checked with no rolls (green band),
    rolls (grey ticks; green when ticked ✓, orange with a flag). Click to jump: clicked(time)."""

    clicked = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.length, self.fights, self.covered, self.marks = 1.0, [], [], []
        self.setMinimumHeight(34); self.setMaximumHeight(34)   # v2.67: taller (was 18)
        self.current = None   # v2.67: the selected row's time, drawn as a marker
        self.fmt = lambda t: f"{int(t) // 3600}:{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
        self.setMouseTracking(True)   # v2.65: the tooltip says the time under the pointer and what is there
        self.setToolTip("The whole session: red = fights, green band = checked with no rolls, ticks = rolls (green ✓ ticked, "
                        "orange = a flag to check). Click to go there.")

    def describe(self, t):
        """v2.65: the time t and what the strip shows there (a fight, checked, the nearest roll)."""
        span = self.length / max(1, self.width())
        parts = [self.fmt(t)]
        if any(a <= t <= b for a, b in self.fights):
            parts.append("in a fight")
        if any(a <= t <= b for a, b in self.covered):
            parts.append("checked, no rolls")
        near = [(abs(m - t), m, kind) for m, kind in self.marks if abs(m - t) <= 3 * span]
        if near:
            _d, m, kind = min(near)
            parts.append(f"roll at {self.fmt(m)}" + {"ticked": " (ticked ✓)", "flag": " (a flag to check)"}.get(kind, " (not ticked)"))
        return " · ".join(parts) + " · click to go there"

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        x = e.position().x() if hasattr(e, "position") else e.x()
        t = self.length * max(0.0, min(1.0, x / max(1, self.width() - 1)))
        gp = e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos()
        QToolTip.showText(gp, self.describe(t), self)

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
            p.fillRect(self._x(a), h - 8, max(2, self._x(b) - self._x(a)), 8, QColor(60, 170, 80, 170))
        p.setPen(QColor(150, 150, 150, 160))   # v2.67: a mark and label every hour
        hour = 3600
        while hour < self.length:
            x = self._x(hour); p.drawLine(x, 0, x, 5); p.drawText(x + 2, 11, f"{hour // 3600}h"); hour += 3600
        colours = {"ticked": QColor(40, 150, 60), "flag": QColor(230, 140, 20), "": QColor(110, 110, 110)}
        for t, kind in self.marks:
            p.setPen(colours.get(kind, colours[""]))
            x = self._x(t)
            p.drawLine(x, 12, x, h - 10)
        if self.current is not None:   # v2.67: where the selected row is
            p.setPen(QColor(88, 166, 255)); x = self._x(self.current)
            p.drawLine(x, 0, x, h); p.drawLine(x - 1, 0, x - 1, h)
        p.end()

    def mousePressEvent(self, e):
        x = e.position().x() if hasattr(e, "position") else e.x()
        self.clicked.emit(self.length * max(0.0, min(1.0, x / max(1, self.width() - 1))))
