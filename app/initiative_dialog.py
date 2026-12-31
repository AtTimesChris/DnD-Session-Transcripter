"""v2.128: everybody's initiative for one fight in one table: name, number, the line it was said on. Saved by the roll finder
(`save_initiative`), each number as a roll of its own, so stats and the Fights tab read them as before."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIntValidator, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import initiative
from .theme import tone
from .turn_order import woven


class InitiativeDialog(QDialog):
    ADV = [("Normal", ""), ("Advantage", "adv"), ("Disadvantage", "dis"), ("Both (straight)", "both")]
    NAT = [("—", None), ("natural 20", 20), ("natural 1", 1)]

    def __init__(self, finder, table):
        """table: {"title", "ask", "rows": [{"name", "total", "nat", "adv", "line", "npc", "key"}], "heard": [(line, number, nat)], "lines", "targets"}"""
        super().__init__(finder)
        self.finder, self.table = finder, table
        self.setWindowTitle(table["title"])
        lay = QVBoxLayout(self)
        about = QLabel("One number for each person. Leave a number empty when it was not said. The order is worked out when you save.")
        about.setWordWrap(True); tone(about, "dim"); lay.addWidget(about)
        top = QHBoxLayout(); top.addWidget(QLabel("Asked for on")); self.ask = self._lines(table.get("ask"), "— not said —"); top.addWidget(self.ask, 1)
        self.play_all = QPushButton("▶ Play all of it"); self.play_all.clicked.connect(self._play_all); self.play_all.setVisible(bool(finder.play)); top.addWidget(self.play_all)
        lay.addLayout(top)
        body = QWidget(); outer = QVBoxLayout(body); outer.setContentsMargins(0, 0, 0, 0); self.grid = QGridLayout(); outer.addLayout(self.grid); outer.addStretch()
        for c, t in enumerate(("Who", "Number", "Natural", "Adv / Dis", "Said on", "", "")):
            self.grid.addWidget(tone(QLabel(t), "dim"), 0, c)
        self.grid.setColumnStretch(0, 2); self.grid.setColumnStretch(4, 5)
        scroll = self.scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(body); lay.addWidget(scroll, 3)
        self.rows, self.current, self._new = [], None, None; scroll.verticalScrollBar().rangeChanged.connect(self._show_new)
        for r in table["rows"]:
            self.add(r)
        add = QPushButton("+ Creature or guest"); add.clicked.connect(lambda: self.add({"npc": True}, focus=True))
        add.setToolTip("An enemy, a pet or somebody who only plays today. Counted with the DM's rolls, not a player's.")
        side = QHBoxLayout(); side.addWidget(add)
        if table.get("perhaps"):   # v2.134
            more = QComboBox(); more.addItem("+ Named in this fight…", None)
            for p in table["perhaps"]:
                more.addItem(f"{p['name']}  ({finder.fmt_time(float(p['joined']))[:8]}: {p['why']})", p)
            more.activated.connect(lambda i: i and (self.add({"npc": True, "name": more.itemData(i)["name"], "group": more.itemData(i)["group"], "joined": more.itemData(i)["joined"], "after": "?"}), more.removeItem(i), more.setCurrentIndex(0), self._tell()))
            side.addWidget(more)
        side.addStretch(); lay.addLayout(side)
        box = QGroupBox("Numbers heard, given to nobody yet"); bl = QVBoxLayout(box)
        self.heard = QListWidget(); bl.addWidget(self.heard)
        for s, n, nat in table["heard"]:
            who = finder.ctx.who(s.get("speaker_id", "")) if s.get("speaker_id") else "?"
            it = QListWidgetItem(f"{n}    {finder.fmt_time(float(s['start']))[:8]}  {who}: {str(s.get('text') or '').strip()}"); it.setData(Qt.UserRole, (s, n, nat)); self.heard.addItem(it)
        row = QHBoxLayout(); self.give_btn = QPushButton("Give to…"); self.give_btn.clicked.connect(self.give); row.addWidget(self.give_btn, 1)
        play = QPushButton("▶ Play"); play.clicked.connect(lambda: self._play((self.heard.currentItem().data(Qt.UserRole)[0]) if self.heard.currentItem() else None)); play.setVisible(bool(finder.play)); row.addWidget(play)
        bl.addLayout(row); self.heard.itemDoubleClicked.connect(lambda *_: self.give()); lay.addWidget(box, 2); box.setVisible(self.heard.count() > 0)
        if self.heard.count():
            self.heard.setCurrentRow(0)
        self.preview = QLabel(); self.preview.setWordWrap(True); lay.addWidget(self.preview)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel); b.accepted.connect(self.accept); b.rejected.connect(self.reject); lay.addWidget(b)
        for k in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(k), self, activated=self.accept)
        self._mark(next((r for r in self.rows if not r["number"].text()), self.rows[0] if self.rows else None)); self._tell()
        from .window_state import fit_screen, remember; fit_screen(self, 900, 720); remember(self)

    # ---- the rows ----
    def _lines(self, chosen, empty="—"):
        from .roll_form import LineCombo
        c = LineCombo(lambda: self.table.get("near")); c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); c.setMinimumContentsLength(14)
        c.addItem(empty, "")
        for s in self.table["lines"]:
            c.addItem(f"{self.finder.fmt_time(float(s['start']))[:8]}  {self.finder.ctx.who(s.get('speaker_id', ''))}: {str(s.get('text') or '').strip()[:90]}", s.get("_edit_id"))
        c.setCurrentIndex(max(0, c.findData(chosen or "")))
        return c

    def add(self, r, focus=False):
        w = {"joined": r.get("joined"), "group": bool(r.get("group")), "after": QComboBox(), "want": r.get("after"), "key": r.get("key") or "", "npc": bool(r.get("npc")), "name": QComboBox(), "number": QLineEdit(), "nat": QComboBox(), "adv": QComboBox(), "line": self._lines(r.get("line")), "play": QPushButton("▶"), "first": QCheckBox("first")}
        w["first"].setChecked(bool(r.get("first"))); w["first"].hide(); w["first"].toggled.connect(self._tell)
        w["first"].setToolTip("The same number as somebody else: tick who goes first. Without a tick: the higher Dexterity modifier, then the order called at the table.")
        w["name"].setEditable(True); w["name"].addItems([""] + list(self.table["targets"] if w["npc"] else self.finder._who_names())); w["name"].setCurrentText(r.get("name") or "")
        w["name"].lineEdit().setPlaceholderText("which creature or guest" if w["npc"] else "who")
        w["number"].setValidator(QIntValidator(-9, 60, w["number"])); w["number"].setPlaceholderText("not said"); w["number"].setMaximumWidth(80)
        w["number"].setText("" if r.get("total") is None else str(r["total"]))
        for k, items in (("nat", self.NAT), ("adv", self.ADV)):
            for t, v in items:
                w[k].addItem(t, v)
            w[k].setCurrentIndex(max(0, w[k].findData(r.get(k) or (None if k == "nat" else ""))))
        w["play"].setMaximumWidth(34); w["play"].clicked.connect(lambda: self._play(self._line(w["line"].currentData()))); w["play"].setVisible(bool(self.finder.play))
        n = len(self.rows) + 1
        for c, k in enumerate(("name", "number", "nat", "adv", "line", "play", "first")):
            self.grid.addWidget(w[k], n, c)
        self.grid.addWidget(w["after"], n, 4); w["after"].hide(); w["after"].setMinimumContentsLength(12); w["after"].activated.connect(lambda *_: w.update(want=w["after"].currentData()))
        w["after"].setToolTip("No number was said for it: where it stood in the order. Enemies of one kind usually share one place.")
        self.rows.append(w)
        w["number"].textChanged.connect(self._tell); w["name"].currentTextChanged.connect(self._tell); w["nat"].currentIndexChanged.connect(self._tell)
        for box in (w["number"], w["name"].lineEdit()):
            box.installEventFilter(self)
        if focus:
            self._mark(w); w["name"].setFocus()
            self._new = w["name"]   # v2.148.4: brought into view once the list has grown (_show_new); in a long list it was added out of sight
            QTimer.singleShot(60, self, self._show_new); QTimer.singleShot(400, self, lambda new=w["name"]: self._new is new and (self._show_new(), setattr(self, "_new", None)))   # v2.155: only its own: pressed quickly, an earlier row's end took the newest one's place
        return w

    def _show_new(self, *_):
        if self._new is not None:
            self.scroll.ensureWidgetVisible(self._new)

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.FocusIn:
            w = next((w for w in self.rows if obj in (w["number"], w["name"].lineEdit())), None)
            if w is not None:
                self._mark(w)
        return super().eventFilter(obj, ev)

    def _mark(self, w):
        self.current = w
        if hasattr(self, "give_btn"):
            self.give_btn.setText(f"Give to {w['name'].currentText().strip() or 'the marked row'}" if w else "Give to…")

    def give(self):
        """The number chosen below goes to the person whose row you were in last; then the next one without a number."""
        it, w = self.heard.currentItem(), self.current
        if it is None or w is None:
            return
        s, n, nat = it.data(Qt.UserRole)
        w["number"].setText(str(n)); w["nat"].setCurrentIndex(max(0, w["nat"].findData(nat))); w["line"].setCurrentIndex(max(0, w["line"].findData(s.get("_edit_id"))))
        self.heard.takeItem(self.heard.row(it))
        self._mark(next((r for r in self.rows if not r["number"].text().strip() and r["nat"].currentData() is None), w))

    # ---- listening ----
    def _line(self, eid):
        return next((s for s in self.table["lines"] if eid and s.get("_edit_id") == eid), None)

    def _play(self, s):
        if s and self.finder.play:
            self.finder.play(float(s["start"]), float(s["end"]))

    def _play_all(self):
        at = [self._line(self.ask.currentData())] + [self._line(w["line"].currentData()) for w in self.rows]
        at = [s for s in at if s]
        if at and self.finder.play:
            self.finder.play(min(float(s["start"]) for s in at), max(float(s["end"]) for s in at))

    # ---- what it says ----
    def values(self):
        out = []
        for w in self.rows:
            t = w["number"].text().strip()
            out.append({"key": w["key"], "npc": w["npc"], "name": w["name"].currentText().strip(), "total": int(t) if t.lstrip("-").isdigit() else None,
                        "nat": w["nat"].currentData(), "adv": w["adv"].currentData() or "", "line": w["line"].currentData() or "", "first": w["first"].isChecked() and not w["first"].isHidden(), "group": w["group"], "joined": w["joined"], "after": w["want"] if w["npc"] else None})
        return {"ask": self.ask.currentData() or "", "rows": out}

    def _tell(self, *_):
        if not hasattr(self, "preview"):
            return
        rows = self.values()["rows"]
        said = [{"character": r["name"] or "?", "result": {"total": r["total"], "nat": r["nat"]}, "goes_first": r["first"]} for r in rows if r["total"] is not None or r["nat"]]
        same = [r["total"] for r in rows if r["total"] is not None]
        for w, r in zip(self.rows, rows):   # a creature with no number: its place
            on = w["npc"] and r["total"] is None and not r["nat"]; w["after"].setVisible(on); w["line"].setVisible(not on); w["play"].setVisible(not on and bool(self.finder.play))
            if on:
                of = [("place not known", None), ("joined later" + (f", {self.finder.fmt_time(float(w['joined']))[:8]}" if w["joined"] else ""), "?"), ("goes first", "")] + [(f"after {x['name']}", x["name"]) for x in rows if x["name"] and x["name"] != r["name"]]
                if [w["after"].itemText(i) for i in range(w["after"].count())] != [t for t, _v in of]:
                    w["after"].clear()
                    for t, v in of:
                        w["after"].addItem(t, v)
                w["after"].setCurrentIndex(next((i for i, (_t, v) in enumerate(of) if v == w["want"]), 0))
        for w, r in zip(self.rows, rows):   # only where there is a tie to decide
            w["first"].setVisible(r["total"] is not None and same.count(r["total"]) > 1)
        how = {"dex": self.table.get("dex") or (lambda n: None), "called": self.table.get("called") or (lambda n: None)}
        ties = list(dict.fromkeys(f"tie at {initiative.number(x)}: {why}" for x, why in initiative.in_order(said, **how) if why))
        left = [r["name"] for r in rows if r["name"] and r["total"] is None and not r["nat"] and r["after"] is None]
        placed = [{"name": r["name"], "after": r["after"]} for r in rows if r["name"] and r["npc"] and r["total"] is None and not r["nat"] and r["after"] not in (None, "?")]
        later = [r["name"] for r in rows if r["name"] and r["npc"] and r["total"] is None and r["after"] == "?"]
        order = initiative.order(said, **how); num = {}
        for w_, n in order:
            num.setdefault(w_, []).append(n)
        self.preview.setText("Order: " + (", ".join(f"{w_} {num[w_].pop(0)}" if num.get(w_) else w_ for w_ in woven([w_ for w_, _n in order], placed)) or "nobody yet") + (f"\nJoined later: {', '.join(later)}" if later else "") + "".join(f"\n{t}" for t in ties) + (f"\nNo number: {', '.join(left)}" if left else ""))
