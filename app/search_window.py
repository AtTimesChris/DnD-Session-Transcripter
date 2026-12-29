"""v2.65: Search transcripts: find words in every transcript of the campaign and open the editor at a line.

Non-modal. It reads the transcripts through `load_runs(all_versions)` (the main window gives the saved versions, with
the text of any open editor in place of its saved copy) and opens a line through `open_at(run_id, start)`. Nothing is
changed here."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout)

from .transcript_search import highlight_html, search_runs


def fmt_time(t):
    t = int(float(t or 0))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


class TranscriptSearchDialog(QDialog):
    notice_name = "Search transcripts"
    HEADS = ["Session", "Time", "Who", "Line", "✓"]

    def __init__(self, campaign_name, load_runs, open_at, parent=None):
        super().__init__(parent)
        self.load_runs, self.open_at = load_runs, open_at
        self.hits, self._runs, self._runs_all = [], None, None
        self.setWindowTitle(f"Search transcripts · {campaign_name}")
        from .window_state import fit_screen; fit_screen(self, 1100, 700)
        lay = QVBoxLayout(self)
        tip = QLabel('Words in every transcript of this campaign. All the words must be on the line, in any order; put '
                     '"words in quotes" to find them together. Case and accents are ignored. Double-click a line (or press '
                     'Enter) to open the editor there. Nothing is changed here.')
        tip.setWordWrap(True); lay.addWidget(tip)
        row = QHBoxLayout()
        self.query = QLineEdit(); self.query.setPlaceholderText('Search, e.g. silver key  or  "the old mill"')
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self._enter)
        row.addWidget(self.query, 1)
        self.whole = QCheckBox("Whole words")
        self.whole.setToolTip('Only whole words: "elf" does not find "shelf" or "himself".')
        row.addWidget(self.whole)
        self.versions = QCheckBox("All versions")
        self.versions.setToolTip("Also search older transcript versions of each recording (normally only the newest).")
        row.addWidget(self.versions)
        row.addWidget(QLabel("Who:"))
        self.who = QComboBox(); self.who.setMinimumWidth(130)
        self.who.setToolTip("Only the lines of one person (as named in each transcript's speaker list).")
        row.addWidget(self.who)
        lay.addLayout(row)
        self.count = QLabel(""); lay.addWidget(self.count)
        split = QSplitter(Qt.Vertical)
        self.table = QTableWidget(0, len(self.HEADS)); self.table.setHorizontalHeaderLabels(self.HEADS)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True); self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        h = self.table.horizontalHeader()
        for c in (0, 1, 2, 4):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.horizontalHeaderItem(4).setToolTip("✓ = the line is Reviewed")
        self.table.cellDoubleClicked.connect(lambda r, _c: self._open(r))
        self.table.currentCellChanged.connect(lambda r, *_: self._preview(r))
        split.addWidget(self.table)
        self.context = QTextBrowser(); self.context.setOpenLinks(False)
        split.addWidget(self.context)
        split.setSizes([520, 140])
        lay.addWidget(split, 1)
        bottom = QHBoxLayout()
        self.open_btn = QPushButton("Open in the editor"); self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(lambda: self._open(self.table.currentRow()))
        bottom.addStretch(); bottom.addWidget(self.open_btn)
        close = QPushButton("Close"); close.clicked.connect(self.close); bottom.addWidget(close)
        lay.addLayout(bottom)
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(300)
        self._timer.timeout.connect(self.run_search)
        self.query.textChanged.connect(lambda *_: self._timer.start())
        for box in (self.whole, self.versions):
            box.toggled.connect(lambda *_: self.run_search())
        self.versions.toggled.connect(lambda *_: self._fill_who())
        self.who.currentIndexChanged.connect(lambda *_: self.run_search())
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: (self.query.setFocus(), self.query.selectAll()))
        self._fill_who()
        from .window_state import remember, separate, get_value
        from .notices import attach
        remember(self); separate(self); attach(self)
        self.whole.setChecked(str(get_value("search/whole", "false")).lower() == "true")

    # ---- data ----
    def reload(self):
        """Read the transcripts again (they may have been edited since the window opened)."""
        self._runs = self._runs_all = None
        self._fill_who(); self.run_search()

    def _data(self):
        if self.versions.isChecked():
            if self._runs_all is None:
                self._runs_all = list(self.load_runs(True))
            return self._runs_all
        if self._runs is None:
            self._runs = list(self.load_runs(False))
        return self._runs

    def _fill_who(self):
        from .transcript_search import speaker_name
        names = set()
        for run in self._data():
            smap = run.get("speaker_map") or {}
            for s in run.get("segments") or []:
                names.add(speaker_name(s.get("speaker_id"), smap))
        keep = self.who.currentData()
        self.who.blockSignals(True); self.who.clear(); self.who.addItem("Anyone", "")
        for n in sorted(names, key=str.casefold):
            self.who.addItem(n, n)
        i = self.who.findData(keep or "")
        self.who.setCurrentIndex(max(0, i)); self.who.blockSignals(False)

    # ---- search ----
    def run_search(self):
        from .window_state import set_value
        set_value("search/whole", "true" if self.whole.isChecked() else "false")
        text = self.query.text().strip()
        self._last_query = self.query.text()
        self.hits, more = search_runs(self._data(), text, self.whole.isChecked(), self.who.currentData() or "")
        t = self.table
        t.setUpdatesEnabled(False); t.setRowCount(0); t.setRowCount(len(self.hits))
        for r, hit in enumerate(self.hits):
            vals = [hit["session"], fmt_time(hit["start"]), hit["speaker"], hit["text"], "✓" if hit["reviewed"] else ""]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 1:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                t.setItem(r, c, it)
        t.setUpdatesEnabled(True)
        t.resizeRowsToContents()
        sessions = len({h["run_id"] for h in self.hits})
        if not text:
            self.count.setText("Type a word to search.")
        elif not self.hits:
            self.count.setText("No lines found.")
        else:
            self.count.setText(f"{len(self.hits)} line(s) in {sessions} session(s)" +
                               (" · showing the first ones only: add a word to narrow it down" if more else ""))
        self.open_btn.setEnabled(bool(self.hits))
        if self.hits:
            t.setCurrentCell(0, 3)
        else:
            self.context.clear()

    def _preview(self, row):
        if not (0 <= row < len(self.hits)):
            self.context.clear(); return
        import html
        hit = self.hits[row]
        dim = "<span style='color:#888'>{}</span>"
        parts = [f"<p><b>{html.escape(hit['session'])}</b> · {fmt_time(hit['start'])} · {html.escape(hit['speaker'])}</p>"]
        if hit["before"]:
            parts.append("<p>" + dim.format("before: " + html.escape(hit["before"])) + "</p>")
        parts.append("<p>" + highlight_html(hit["text"], hit["spans"]) + "</p>")
        if hit["after"]:
            parts.append("<p>" + dim.format("after: " + html.escape(hit["after"])) + "</p>")
        self.context.setHtml("".join(parts))

    def _enter(self):
        self._timer.stop()
        if self.hits and self.table.currentRow() >= 0 and self.query.text().strip():
            # a search already shown: Enter opens the chosen line; otherwise search now
            if getattr(self, "_last_query", None) == self.query.text():
                self._open(self.table.currentRow()); return
        self.run_search()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.table.hasFocus():
            self._open(self.table.currentRow()); return
        super().keyPressEvent(event)

    def _open(self, row):
        if 0 <= row < len(self.hits):
            hit = self.hits[row]
            self.open_at(hit["run_id"], hit["start"])
