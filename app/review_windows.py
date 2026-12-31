"""Review windows (v2.64): possible duplicates side by side, Unknown speakers' lines, and the session timeline strip of
the roll finder. Nothing here changes the transcript: the windows return your choices and the editor applies them
(after asking, with Undo)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QTableWidget, QTableWidgetItem,
                               QHeaderView, QAbstractItemView, QPushButton, QDialogButtonBox, QWidget, QListWidget,
                               QListWidgetItem, QCheckBox, QLineEdit, QSplitter, QStyledItemDelegate)

KEEP, REMOVE_A, REMOVE_B, MERGE = "keep", "a", "b", "merge"


def _finish(dlg):
    from .window_state import finish
    finish(dlg, own=False)


class DuplicateReviewDialog(QDialog):
    """v2.64 / v2.64.2: possible duplicates, one row per line A with every line it repeats (B), ▶ for each. Two lists per
    row: Remove (Keep both / Remove A / Remove B) and the kept line's times (own / earlier start / later end / both /
    line up by words). removals() -> edit ids to remove; new_times() -> {edit id: (start, end)} (the editor checks them
    against the lines around them before applying). v2.139: Merge into one line, for a pair: merges() -> [{"keep", "gone", "text", "speaker_id", "was"}]."""

    TIMES = [("Own times", "own"), ("Take the earlier start", "start"), ("Take the later end", "end"),
             ("Take both (widest)", "both"), ("Line up by words", "words")]

    def __init__(self, segments, pairs, speaker_label, fmt_time, play=None, parent=None):
        super().__init__(parent)
        from .dedupe import group_pairs
        self.segments, self.play, self.merging = segments, play, {}
        self.groups = group_pairs(segments, pairs)
        self.setWindowTitle(f"Review possible duplicates ({len(self.groups)})")
        from .window_state import fit_screen; fit_screen(self, 1300, 680)
        lay = QVBoxLayout(self)
        tip = QLabel("One row per line A with the lines it repeats (B). Listen with ▶, then choose what to remove and the kept "
                     "line's times: own (nothing changes), the earlier start, the later end, both, or line up by words (each "
                     "kept line takes the times of its own words in the removed line). Merge into one line keeps one line with the words "
                     "you see below the pair: correct them there. Every row starts on Keep both. A time "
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
            if len(g["partners"]) == 1:   # v2.139
                rem.addItem("Merge into one line", MERGE); bl.addWidget(self._merge_line(r, a, segments[g["partners"][0]], speaker_label))
                rem.currentIndexChanged.connect(lambda _=0, r=r: self._merge_shown(r))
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

    def _merge_line(self, r, a, b, speaker_label):
        """The one line the pair becomes: who says it and its words, shown when Merge is chosen."""
        from .dedupe import kept_of, merged_text
        kept = kept_of(a, b); w = QWidget(); col = QVBoxLayout(w); col.setContentsMargins(0, 2, 2, 2); col.setSpacing(2); row = QHBoxLayout(); col.addLayout(row); row.addWidget(QLabel("One line:"))
        who = QComboBox()
        for sid in dict.fromkeys(s.get("speaker_id") or "" for s in (kept, a, b)):
            who.addItem(speaker_label(sid) or "no speaker", sid)
        who.setEnabled(who.count() > 1); row.addWidget(who, 1)
        words = QLineEdit(merged_text(a, b)); words.setCursorPosition(0); words.setToolTip("The words of the merged line: correct them here."); col.addWidget(words); w.hide()
        self.merging[r] = (w, who, words, kept, b if kept is a else a)
        return w

    def _merge_shown(self, r):
        on = self._rem(r).currentData() == MERGE; w, tm = self.merging[r][0], self._times(r)
        if on == (not w.isHidden()):
            return
        w.setVisible(on); tm.setCurrentIndex(tm.findData("both") if on else 0); self.table.resizeRowToContents(r)
        if on:
            self.merging[r][2].setFocus()

    def merges(self):
        """[{"keep": id, "gone": id, "text", "speaker_id", "was": {id: words as they were listed}}]"""
        out = []
        for r, (_w, who, words, kept, gone) in self.merging.items():
            if self._rem(r).currentData() == MERGE and words.text().strip():
                out.append({"keep": kept["_edit_id"], "gone": gone["_edit_id"], "text": " ".join(words.text().split()), "speaker_id": who.currentData(),
                            "was": {s["_edit_id"]: str(s.get("text") or "").strip() for s in (kept, gone)}})
        return out

    def show_line(self, edit_id):
        """The row with this line selected and in sight."""
        for r, g in enumerate(self.groups):
            if any(self.segments[k].get("_edit_id") == edit_id for k in (g["main"], *g["partners"])):
                self.table.setCurrentCell(r, 0); self.table.scrollToItem(self.table.item(r, 0), QAbstractItemView.PositionAtCenter); return

    def _count(self, *_):
        n = sum(1 for r in range(len(self.groups)) if self._rem(r) is not None and self._rem(r).currentData() != KEEP)
        self.count_label.setText(f"{n} of {len(self.groups)} row(s) set to remove or merge a line · {len(self.removals())} line(s) in all")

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
            elif ch == MERGE and self.merging[r][2].text().strip():
                out.append(self.merging[r][4].get("_edit_id"))
        return [x for x in dict.fromkeys(out) if x]

    def kept_for(self):
        """v2.153: {line to remove: (its words, [per row {line it repeats: its words}])}, as they were listed."""
        words, out = lambda k: str(self.segments[k].get("text") or "").strip(), {}
        for r, g in enumerate(self.groups):
            ch, a, bs = self._rem(r).currentData(), g["main"], g["partners"]
            for k, others in ([(a, bs)] if ch == REMOVE_A else [(b, [a]) for b in bs] if ch == REMOVE_B else []):
                eid = self.segments[k].get("_edit_id")
                out.setdefault(eid, (words(k), []))[1].append({self.segments[o].get("_edit_id"): words(o) for o in others})
        return out

    def new_times(self):
        from .dedupe import line_up_by_words, span_times
        out = {}
        for r, g in enumerate(self.groups):
            ch, opt = self._rem(r).currentData(), self._times(r).currentData()
            if ch == KEEP or opt in (None, "own"):
                continue
            a = self.segments[g["main"]]
            bs = [self.segments[k] for k in g["partners"]]
            if ch == MERGE:
                kept, gone = self.merging[r][3:]
                if opt == "words":
                    out.update(line_up_by_words(gone, [kept]))
                elif self.merging[r][2].text().strip():
                    out[kept.get("_edit_id")] = span_times(kept, [gone], opt)
            elif ch == REMOVE_A:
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
        self.was = {s.get("_edit_id"): (s.get("speaker_id") or "", bool(s.get("speaker_confirmed"))) for s in segments}   # v2.153: as listed
        self.setWindowTitle("Unknown speakers")
        from .window_state import fit_screen; fit_screen(self, 1150, 680)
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
    that score. changes() -> {edit_id: (speaker id now, new speaker id)} of the ticked lines shown.

    v2.83: one player at a time (Player list), and the player of any line can be set by hand before it is applied.
    people: [(player, speaker id)] to choose from. "Apply and stay open" sends apply_now(changes) and lists what is left."""

    LEVELS = [("90% sure or more (recommended)", 0.90), ("80% sure or more", 0.80), ("60% sure or more", 0.60),
              ("not sure: every line its likeliest person", 0.0)]
    apply_now = Signal(dict)

    def __init__(self, choose, summary, label, fmt_time, play=None, parent=None, people=()):
        super().__init__(parent)
        self.choose, self.label, self.fmt, self.play = choose, label, fmt_time, play
        self.people = [(str(n), str(i)) for n, i in people]
        self.by_hand, self.unticked = {}, set()   # {edit_id: (player, speaker id)}; kept while the lists above change
        self.setWindowTitle("Match voices"); from .window_state import fit_screen; fit_screen(self, 1000, 640)
        lay = QVBoxLayout(self)
        tip = QLabel(summary + " Below are the lines that would get another speaker. Untick a line to leave it as it is; Space or a "
                     "double-click plays it. Reviewed lines are never changed, the lines are not ticked Reviewed, and one Ctrl+Z "
                     "undoes it all. Nothing changes until you press Apply, and only the lines shown are applied.")
        tip.setWordWrap(True); lay.addWidget(tip)
        top = QHBoxLayout(); top.addWidget(QLabel("Change lines the voice is"))
        self.level = QComboBox()
        for text, value in self.LEVELS:
            self.level.addItem(text, value)
        self.level.setToolTip("How sure the voice match must be. On a Reviewed session the lines changed at 90% were right about 9 times in "
                              "10. The lower the score, the more lines are changed and the more of them are wrong. The last choice gives every line the person it "
                              "sounds most like: about 6 in 10 of the unsure ones are right then, instead of 4 in 10; they stay in Show → Voice fits nobody well.")
        self.level.currentIndexChanged.connect(self._fill)
        self.count = QLabel(); top.addWidget(self.level)
        top.addWidget(QLabel("Player"))
        self.player = QComboBox(); self.player.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.player.setToolTip("Show one player's lines only: the ones that would become theirs (→) and the ones that would stop being theirs (←). "
                               "Apply then changes only the lines shown.")
        self.player.currentIndexChanged.connect(self._show)
        top.addWidget(self.player); top.addWidget(self.count); top.addStretch(); lay.addLayout(top)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Time", "Speaker now", "By voice", "Sure", "Line"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        h = self.table.horizontalHeader()
        for c, width in ((0, 100), (1, 190), (2, 130), (3, 70)):   # fixed start widths: measuring thousands of rows is slow
            h.resizeSection(c, width)
        h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._play(r)); lay.addWidget(self.table, 1)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Space"), self.table, activated=lambda: self._play(self.table.currentRow()))
        give = QHBoxLayout(); give.addWidget(QLabel("Wrong player? Give the selected lines to"))
        self.give = QComboBox()
        for name, sid in self.people:
            self.give.addItem(name, sid)
        self.give_btn = QPushButton("Set player"); self.give_btn.clicked.connect(self._give)
        self.give_btn.setToolTip("Changes who the selected lines (Ctrl / Shift-click for several) will be given to when you press Apply.")
        self.tick_btn, self.untick_btn = QPushButton("Tick selected"), QPushButton("Untick selected")
        self.tick_btn.clicked.connect(lambda: self._tick(True)); self.untick_btn.clicked.connect(lambda: self._tick(False))
        for w in (self.give, self.give_btn, self.tick_btn, self.untick_btn):
            give.addWidget(w)
        give.addStretch(); lay.addLayout(give)
        self.give.setEnabled(bool(self.people)); self.give_btn.setEnabled(bool(self.people))
        b = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.apply_btn = b.addButton("Apply to the ticked lines", QDialogButtonBox.AcceptRole)
        self.stay_btn = b.addButton("Apply and stay open", QDialogButtonBox.ActionRole)
        self.stay_btn.setToolTip("Apply the ticked lines shown, then list what is left: for going through the players one by one.")
        self.apply_btn.clicked.connect(self.accept); self.stay_btn.clicked.connect(self._apply_stay)
        b.rejected.connect(self.reject); lay.addWidget(b)
        self.all_rows, self.rows = [], []
        self._fill()
        _finish(self)

    def _fill(self, *_):
        """The lines at this score, then the Player list with how many lines each has (the chosen player is kept)."""
        self._keep_ticks()
        self.all_rows = list(self.choose(self.level.currentData()))
        chosen = self.player.currentData()
        self.player.blockSignals(True); self.player.clear()
        self.player.addItem(f"Everyone ({len(self.all_rows)})", "")
        names = {c["person"].casefold(): c["person"] for c in self.all_rows}
        for name, sid in self.people:
            names.setdefault(name.casefold(), name)
        for key, name in sorted(names.items()):
            to, gone = self._of_player(name, "to"), self._of_player(name, "was")
            if to or gone:
                self.player.addItem(f"{name} (→ {len(to)}, ← {len(gone)})", name)
        self.player.setCurrentIndex(max(0, self.player.findData(chosen)) if chosen else 0)
        self.player.blockSignals(False)
        self._show()

    def _of_player(self, name, side):
        if side == "to":
            return [c for c in self.all_rows if self._target(c)[0].casefold() == name.casefold()]
        ids = {i for n, i in self.people if n.casefold() == name.casefold()}
        return [c for c in self.all_rows if c["was"] in ids]

    def _target(self, c):
        """(player, speaker id) the line will be given to: yours when you set one, else the voice's."""
        return self.by_hand.get(c["edit_id"], (c["person"], c["to"]))

    def _keep_ticks(self):
        for r, c in enumerate(self.rows):
            item = self.table.item(r, 0)
            if item is not None:
                (self.unticked.discard if item.checkState() == Qt.Checked else self.unticked.add)(c["edit_id"])

    def _show(self, *_):
        self._keep_ticks()
        name = self.player.currentData() or ""
        ids = {c["edit_id"] for side in ("to", "was") for c in self._of_player(name, side)} if name else None
        self.rows = [c for c in self.all_rows if ids is None or c["edit_id"] in ids]
        self.table.setRowCount(len(self.rows))
        for r, c in enumerate(self.rows):
            tick = QTableWidgetItem(self.fmt(c["start"])[:8])
            tick.setFlags(tick.flags() | Qt.ItemIsUserCheckable)
            tick.setCheckState(Qt.Unchecked if c["edit_id"] in self.unticked else Qt.Checked)
            self.table.setItem(r, 0, tick)
            mine = c["edit_id"] in self.by_hand
            for k, v in enumerate((self.label(c["was"]) if c["was"] else "no speaker", self._target(c)[0],
                                   "you" if mine else f"{int(100 * c['score'])}%", c["text"]), 1):
                self.table.setItem(r, k, QTableWidgetItem(v))
        self.count.setText(f"{len(self.rows)} line(s)")
        self.apply_btn.setEnabled(bool(self.rows)); self.stay_btn.setEnabled(bool(self.rows))

    def _selected(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _tick(self, on):
        for r in self._selected():
            self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _give(self):
        name, sid = self.give.currentText(), self.give.currentData()
        picked = self._selected()
        if not sid or not picked:
            return
        for r in picked:
            c = self.rows[r]
            if (name, sid) == (c["person"], c["to"]):
                self.by_hand.pop(c["edit_id"], None)
            else:
                self.by_hand[c["edit_id"]] = (name, sid)
            self.table.item(r, 0).setCheckState(Qt.Checked)
            self.table.item(r, 2).setText(name)
            self.table.item(r, 3).setText("you" if c["edit_id"] in self.by_hand else f"{int(100 * c['score'])}%")

    def _apply_stay(self):
        picked = self.changes()
        if picked:
            self.apply_now.emit(picked)
            self._fill()

    def _play(self, r):
        if self.play is not None and 0 <= r < len(self.rows):
            self.play(self.rows[r]["start"], self.rows[r]["end"])

    def changes(self):
        """A line given by hand to the speaker it already has is no change."""
        return {c["edit_id"]: (c["was"], self._target(c)[1]) for r, c in enumerate(self.rows)
                if self.table.item(r, 0).checkState() == Qt.Checked and self._target(c)[1] != c["was"]}


class _UnderBox(QStyledItemDelegate):
    """v2.140.1: a cell with a list in it: its own words are not drawn, as they show through the list in the dark theme."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index); option.text = ""


class SplitSpeakersDialog(QDialog):
    """v2.140: one stretch of Missed speech as the lines of two people. parts(): missed_speech.split_parts."""

    def __init__(self, h, people, fmt_time, play=None, parent=None):
        super().__init__(parent); from . import missed_speech as ms
        self.h = h; self.setWindowTitle("Split between two speakers"); self.setMinimumWidth(640); lay = QVBoxLayout(self)
        said = [(t, ms.speaker_of(h) if not n else "") for n, t in enumerate(ms.halves(h["text"]))]
        tip = QLabel(f"{fmt_time(h['start'])} – {fmt_time(h['end'])}. Put each person's words in their own box and choose who says them."); tip.setWordWrap(True); lay.addWidget(tip)
        self.words, self.who = [], []
        for n, (text, sid) in enumerate(said):
            row = QHBoxLayout(); who = QComboBox(); who.addItem("Who says it?", "")
            for s, label in people:
                who.addItem(label, s)
            who.setCurrentIndex(max(0, who.findData(sid))); words = QLineEdit(text); words.setCursorPosition(0)
            words.textChanged.connect(self._can); row.addWidget(QLabel("First" if not n else "Second")); row.addWidget(who); row.addWidget(words, 1); lay.addLayout(row)
            self.words.append(words); self.who.append(who)
        self.together = QCheckBox("They talk at the same time"); self.together.setChecked(bool(h.get("over")))
        self.together.setToolTip("Both lines get the whole time. Without it, the second line starts where the first one ends."); lay.addWidget(self.together)
        row = QHBoxLayout()
        if play is not None:
            b = QPushButton("▶ Play"); b.setAutoDefault(False); b.clicked.connect(lambda: play()); row.addWidget(b)
        row.addStretch(); self.ok = QPushButton("Split"); self.ok.setDefault(True); self.ok.clicked.connect(self.accept); row.addWidget(self.ok)
        b = QPushButton("Cancel"); b.setAutoDefault(False); b.clicked.connect(self.reject); row.addWidget(b); lay.addLayout(row); self._can()

    def _can(self, *_):
        self.ok.setEnabled(all(w.text().strip() for w in self.words))

    def parts(self):
        from .missed_speech import split_parts
        first, second = split_parts(self.h, [(" ".join(w.text().split()), c.currentData() or "") for w, c in zip(self.words, self.who)], self.together.isChecked())
        return [first, second if self.who[1].currentData() else dict(second, who="", group="", voice=None)]   # not the first one's guess


class MissedSpeechDialog(QDialog):
    """v2.83 (C5): speech Whisper wrote nothing for, heard again (missed_speech.heard_lines). Tick the lines to add; play and
    put the words right first. signals: add(list of lines), dropped(list of the lines left), listen_again()."""

    add = Signal(list)
    add_match = Signal(list)      # v2.83: the same, then Match voices on them
    dropped = Signal(list)
    listen_again = Signal()
    second_voices = Signal()
    who_says = Signal(list)       # v2.140: listen who says each of these; the answer comes in voices()
    judged = Signal(list, list)   # the lines added, the lines taken off (choice_memory)

    def __init__(self, heard, label, fmt_time, play=None, parent=None, counts=None, people=None, marks=None):
        super().__init__(parent); self.people = people or (lambda: [])   # () -> [(speaker id, name)]
        self.marks = marks or (lambda text: [])   # text with | or {name} -> [(words, speaker id)] as in the editor; [] when a name is not known
        self.heard, self.label, self.fmt, self.play, self.counts = [dict(h, little=True) if h.get("beside") and not h.get("yours") else h for h in heard], label, fmt_time, play, dict(counts or {})
        self.setWindowTitle("Missed speech"); from .window_state import fit_screen; fit_screen(self, 980, 600)
        lay = QVBoxLayout(self)
        tip = QLabel("Someone was talking here, but the transcript has no line. Whisper listened to each stretch by itself. On a session Reviewed by hand "
                     "about two thirds of the ticked lines were speech that belonged in it; the words are often only partly right. Space or a "
                     "double-click on the time plays it; double-click the words to change them. Enter adds the selected line, Delete takes it off as not needed; both play the next one. Added lines are not ticked Reviewed, and one Ctrl+Z in the editor takes them out."
                     "\nThe speaker is a guess until you choose one: a speaker you choose is kept, also by Add and match voices. ⚠ = the guess is the same person as the line it lies over."
                     + ("\n⇄ = said while someone else was talking, heard by a second model (DiCoW). About 4 in 10 belong in the transcript, so they are not ticked: "
                        "play them first. It writes no capitals or punctuation." if any(h.get("over") for h in heard) else "")
                     + ("\n‖ = a line lies over the same moment already, perhaps with the same words: not ticked. Point at it to read that line." if any(h.get("beside") for h in heard) else ""))
        tip.setWordWrap(True); lay.addWidget(tip)
        self.table = QTableWidget(0, 4); self.table.setHorizontalHeaderLabels(["Time", "Speaker", "Heard", "Likely"]); self.table.setItemDelegateForColumn(1, _UnderBox(self.table))
        h = self.table.horizontalHeader(); h.resizeSection(0, 110); h.resizeSection(1, 270); h.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.cellDoubleClicked.connect(lambda r, c: self._play(r) if c < 2 else None); lay.addWidget(self.table, 1)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("Space"), self.table, activated=lambda: self._play(self.table.currentRow()), context=Qt.WidgetShortcut)
        for key, fn in (("Return", self._add_selected), ("Enter", self._add_selected), ("Delete", self._drop)):   # v2.83; only while the list has the keys, not a cell being edited
            QShortcut(QKeySequence(key), self.table, activated=lambda f=fn: f(key=True), context=Qt.WidgetShortcut).setAutoRepeat(False)
        row, rare = QHBoxLayout(), QHBoxLayout()
        for text, tooltip, fn in (("Add the ticked lines", "Put them in the transcript at their times.", self._add),
                                  ("Add and match voices", "Put the ticked lines in the transcript, then listen to only those and give each the person it sounds most like "
                                   "(Match voices). Not ticked Reviewed; one Ctrl+Z in the editor takes them out. Needs a few Reviewed lines of two people. "
                                   "A speaker you chose yourself is kept.",
                                   lambda: self._add(self.add_match)),
                                  ("Add this line (Enter)", "Put the selected line in the transcript, ticked or not, then go to the next one and play it.", self._add_selected),
                                  ("Not needed (Delete)", "Take the selected lines off this list, then go to the next one and play it.", self._drop),
                                  ("▶ Play (Space)", "Play the selected stretch.", lambda: self._play(self.table.currentRow())),
                                  ("Who says it?", "Listen to the voices of the lines in this list and show who each sounds most like, and how sure that is. Nothing is added. "
                                   "A speaker you chose is kept.", self._who_says),
                                  ("Split between two speakers…", "The selected line holds the words of two people: make it two lines, each with its own speaker. "
                                   "Or type it in the words, as in the editor: {Name} first words | {Name} the other's. Such a line is split by itself when you add it.", self._split),
                                  ("Listen again…", "Run Whisper on the stretches that still have no line.", self.listen_again.emit),
                                  ("⇄ Second voices…", "Listen for what someone said while another person was talking (DiCoW).", self.second_voices.emit)):
            b = QPushButton(text); b.setToolTip(tooltip); b.setAutoDefault(False); b.clicked.connect(lambda _=False, f=fn: f()); (rare if text.startswith(("Who", "Split", "Listen", "⇄")) else row).addWidget(b)
        self.likely = QCheckBox("Likely lines first"); self.likely.toggled.connect(self._order); rare.addWidget(self.likely)
        self.likely.setToolTip("Likely = how often lines like this one (who heard it, its length, how sure the model was) belonged in the transcript. "
                               "It learns from what you add and take off with Not needed; only counts are kept, not the words.")
        self.count = QLabel(); rare.addWidget(self.count); rare.addStretch(); row.addStretch(); lay.addLayout(rare)
        close = QPushButton("Close"); close.setAutoDefault(False); close.clicked.connect(self.close); row.addWidget(close); lay.addLayout(row)
        self._fill(); self.table.itemChanged.connect(self._changed); _finish(self)

    def _changed(self, item):
        """v2.157: words you put right and ticks are kept at once: closing the window without adding the line lost them."""
        if item.column() in (0, 2):
            self.dropped.emit(sorted((x if x["text"] else dict(x, text=h["text"]) for x, h in zip(self._rows(), self.heard)), key=lambda h: h["start"]))   # an emptied cell: the words heard stay

    # ---- v2.140: who says it
    def _speaker_box(self, r, x):
        box = QComboBox(); box.setFocusPolicy(Qt.ClickFocus); box.addItem(self._guess(x), "")
        for sid, name in self.people():
            box.addItem(name, sid)
        box.setCurrentIndex(max(0, box.findData(x.get("who") or ""))); self.table.setCellWidget(r, 1, box); self._warn(r, x)
        box.activated.connect(lambda _i, b=box: self._chosen(b))

    def _guess(self, x):
        from .missed_speech import speaker_of
        sid = speaker_of(dict(x, who="")); sign = ("‖ " if x.get("beside") else "") + ("⇄ " if x.get("over") else "")
        name = self.label(sid).split("—")[-1].strip() if sid else ""
        return sign + ("Who says it?" if not sid else f"{name}: {x['voice'][1]:.0%} by voice" if x.get("voice") else f"{name}: a guess")

    def _warn(self, r, x):
        from .missed_speech import speaker_of
        box = self.table.cellWidget(r, 1); same = not x.get("who") and speaker_of(x) and speaker_of(x) in (x.get("under") or ())
        box.setItemText(0, ("⚠ " if same else "") + self._guess(x))
        box.setToolTip("This is also the speaker of the line it lies over. When two people talk at once, the louder voice can win: listen, and choose." if same else
                       "Chosen by you: kept as it is." if x.get("who") else "A guess: listen, and choose another when it is wrong.")

    def _chosen(self, box):
        r = next((n for n in range(self.table.rowCount()) if self.table.cellWidget(n, 1) is box), -1)
        if r < 0:
            return
        self.heard = self._rows(); self._warn(r, self.heard[r]); self.table.setCurrentCell(r, 0); self.table.setFocus()
        from .activity_log import result
        result("Missed speech speaker", "chosen" if self.heard[r].get("who") else "back to the guess"); self._keep()

    def _keep(self):
        self.dropped.emit(sorted(self.heard, key=lambda h: h["start"]))

    def _who_says(self):
        self.heard = self._rows(); ask = [x for x in self.heard if not x.get("who")]
        if ask:
            self.who_says.emit(ask)

    @staticmethod
    def voice_key(x):
        return f"{float(x['start']):.3f}|{float(x['end']):.3f}"

    def voices(self, found):
        """{voice_key: (speaker id, how sure)}: shown as the guess of the lines that have no speaker of yours."""
        at = self.table.currentRow(); self.heard = [dict(x, voice=list(found[self.voice_key(x)])) if not x.get("who") and self.voice_key(x) in found else x for x in self._rows()]
        self._fill(); self.table.setCurrentCell(max(0, at), 0); self._keep()

    def _split(self):
        r = self.table.currentRow(); rows = self._rows()
        if not 0 <= r < len(rows) or not rows[r]["text"]:
            return
        from .markup_split import has_markup
        if has_markup(rows[r]["text"]):
            got = self._by_marks(rows[r])
            if got:
                self.split_row(r, got)
            return
        d = SplitSpeakersDialog(rows[r], self.people(), self.fmt, (lambda: self._play(r)) if self.play else None, self)
        if d.exec() == QDialog.Accepted:
            self.split_row(r, d.parts())

    def _by_marks(self, x):
        """The lines of a text with | or {name} in it (the editor's own marks); [] when a name is not known (the editor says so)."""
        from .missed_speech import split_parts
        parts = self.marks(x["text"])
        return split_parts(x, parts) if parts else []

    def split_row(self, r, parts):
        rows = self._rows(); self.heard = rows[:r] + list(parts) + rows[r + 1:]; self._fill(); self.table.setCurrentCell(r, 0); self.table.selectRow(r); self.table.setFocus()
        from .activity_log import result
        result("Missed speech split between two speakers"); self._keep()

    def _order(self, *_):
        from .choice_memory import chance
        self.heard = sorted(self._rows(), key=lambda h: (-chance(h, self.counts), h["start"]) if self.likely.isChecked() else (0, h["start"])); self._fill()

    def _judge(self, added, off):
        from .choice_memory import learn
        self.counts = learn(self.counts, added, off); self.judged.emit(added, off)

    def _fill(self):
        from .choice_memory import chance
        self.table.blockSignals(True)   # filled in, not changed by you
        self.table.setRowCount(len(self.heard))
        for r, x in enumerate(self.heard):
            t = QTableWidgetItem(self.fmt(x["start"])[:8]); t.setFlags((t.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
            t.setCheckState(Qt.Unchecked if x.get("little") else Qt.Checked); self.table.setItem(r, 0, t)
            who = QTableWidgetItem(("⇄ " if x.get("over") else "") + (self.label(x["group"]) if x["group"] else "no speaker")); who.setFlags(who.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 1, who); self.table.setItem(r, 2, QTableWidgetItem(x["text"]))
            if x.get("beside"):   # v2.139
                for c in (0, 1, 2):
                    self.table.item(r, c).setToolTip(f"Not ticked: a line lies over this moment already, perhaps with the same words: “{x['beside']}”")
                who.setText("‖ " + who.text())
            self._speaker_box(r, x)
            p = QTableWidgetItem(f"{chance(x, self.counts):.0%}"); p.setFlags(p.flags() & ~Qt.ItemIsEditable); self.table.setItem(r, 3, p)
        self.table.blockSignals(False); self.table.viewport().update()
        self.count.setText(f"{len(self.heard)} stretch(es)")

    def _rows(self):
        """The list with the words as they read now; changed words lose Whisper's word list (its times no longer fit)."""
        out = []
        for r, x in enumerate(self.heard):
            text = " ".join(self.table.item(r, 2).text().split()); little = self.table.item(r, 0).checkState() != Qt.Checked
            out.append(dict(x, text=text, words=x.get("words") if text == x["text"] else [], who=self.table.cellWidget(r, 1).currentData() or "", little=little,
                            **({"yours": True} if x.get("yours") or little != bool(x.get("little")) else {})))   # a tick of yours is not taken off again
        return out

    def _add(self, signal=None):
        rows = self._rows()
        self._put(rows, [r for r, x in enumerate(rows) if not x["little"] and x["text"]], signal)

    def _put(self, rows, take, signal=None):
        """Rows `take` into the transcript: the editor leaves out what it has already (_add_missed)."""
        from .markup_split import has_markup
        out = {r: self._by_marks(rows[r]) if has_markup(rows[r]["text"]) else [rows[r]] for r in take}   # v2.140
        take = [r for r in take if out[r]]   # one whose names are not known stays on the list
        if take:
            chosen = [x for r in take for x in out[r]]
            self.heard = [x for r, x in enumerate(rows) if r not in take]; self._judge(chosen, []); self._fill()
            (signal or self.add).emit(chosen); self.dropped.emit(sorted(self.heard, key=lambda h: h["start"]))

    def _add_selected(self, key=False):
        """v2.83 (Enter): the selected line(s), ticked or not; then the next one."""
        rows = self._rows(); take = [r for r in self._selected() if rows[r]["text"]]
        if take:
            before = len(rows); self._put(rows, take)
            if len(self.heard) < before:
                self._next(take[0], "added", len(take), key)

    def _selected(self):
        return sorted({i.row() for i in self.table.selectedIndexes()})

    def _next(self, r, what, n, key):
        """The line now in the place of the one dealt with, selected and played."""
        from .activity_log import result
        result("Missed speech one by one", what, f"lines={n}", "with the key" if key else "with the button")
        self.table.setFocus()
        if self.heard:
            r = min(r, len(self.heard) - 1); self.table.setCurrentCell(r, 0); self.table.selectRow(r); self._play(r)

    def _drop(self, key=False):
        gone = self._selected()
        if gone:
            rows = self._rows()
            self.heard = [x for r, x in enumerate(rows) if r not in gone]; self._judge([], [x for r, x in enumerate(rows) if r in gone]); self._fill()
            self.dropped.emit(sorted(self.heard, key=lambda h: h["start"])); self._next(gone[0], "not needed", len(gone), key)

    def _play(self, r):
        if self.play is not None and 0 <= r < len(self.heard):
            self.play(max(0.0, self.heard[r]["start"] - 0.5), self.heard[r]["end"] + 0.5)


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
