"""v2.133: going through a session's rolls one at a time. The list, Possible rolls and Asks with no answer in one line of questions, in the order of
the session: hear it, read in one sentence what was understood, press Right, Fix or Not a roll. Everything is done by the roll finder itself, so
folders, ticks, answers and Ctrl+Z are the same as in its list."""
import html

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QMenu, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout

from .theme import tone


def entries(finder):
    """[{"t", "key", "row" or "cand"}] what is left to answer, in time order: whole folders not ticked, and rolls that may be missing."""
    _o, parent, children = finder._grouped(finder.all_rows)
    out, beside = [], uncounted(finder)
    for x in finder.all_rows:
        above = next((y for y in finder.all_rows if y["key"] == parent.get(x["key"])), None) if x["key"] in parent else None
        if above is not None and above.get("role") != "askgroup" or x.get("role") == "askgroup" or x.get("checked") or x.get("outcome") in ("ignore", "none") or x.get("repeat"):
            continue
        if x["type"] == "line" and x.get("role") not in ("check", "initiative") or x["key"] in beside:
            continue
        out.append({"t": float(x["start"]), "key": x["key"], "row": x})
    out += [{"t": float(c["start"]), "key": c["key"], "cand": c} for c in finder._possible_list() if not c.get("less")]
    return sorted(out, key=lambda e: (e["t"], e["key"]))


def uncounted(finder):
    """{row key: line} of the rows that count nowhere because the same thing counts on another row ("you take 13": damage taken, and not also dealt)."""
    return {r["key"]: x.get("edit_id") for r in finder.log_rows() if r["kind"] in ("damage_repeat", "roll_repeat") for x in finder.all_rows if x["key"] == r["key"] and not x.get("scene")}


class RollWalk(QDialog):
    def __init__(self, finder, at=None):
        super().__init__(finder)
        self.finder, self.at, self.now, self._watched, self.skipped = finder, at, None, None, set()
        self.setWindowTitle("Go through the rolls")
        lay = QVBoxLayout(self)
        top = QHBoxLayout(); self.count = QLabel(); top.addWidget(self.count, 1); self.bar = QProgressBar(); self.bar.setMaximumWidth(220); top.addWidget(self.bar); lay.addLayout(top)
        self.title = QLabel(); self.title.setWordWrap(True); f = self.title.font(); f.setPointSize(f.pointSize() + 5); f.setBold(True); self.title.setFont(f); lay.addWidget(self.title)
        self.doubt = QLabel(); self.doubt.setWordWrap(True); tone(self.doubt, "notice"); lay.addWidget(self.doubt)
        self.lines = QTextBrowser(); self.lines.setOpenLinks(False); self.lines.anchorClicked.connect(self._line); self.lines.setToolTip("Click a line to hear it."); lay.addWidget(self.lines, 1)
        row = QHBoxLayout(); lay.addLayout(row)
        def button(text, fn, tip):
            b = QPushButton(text); b.setAutoDefault(False); b.setToolTip(tip); b.clicked.connect(fn); row.addWidget(b); return b
        self.back_btn = button("‹ Back (B)", self.back, "The one before, ticked or not.")
        self.play_btn = button("▶ Play (Space)", self.play, "From what led to it to what came of it.")
        self.not_btn = button("Not a roll (N)", self.not_a_roll, "It is not counted. For one that may be missing: it is not offered again.")
        self.fix_btn = button("Fix… (E)", self.fix, "Opens the roll's window; saved, it goes on to the next.")
        self.skip_btn = button("Skip (S)", self.skip, "Later: it stays to be done.")
        self.right_btn = button("✓ Right (Enter)", self.right, "All of it is right: ticked, and on to the next."); self.right_btn.setDefault(True)
        low = QHBoxLayout(); self.auto = QCheckBox("Play each one by itself"); from .window_state import get_value, set_value
        self.auto.setChecked(str(get_value("roll_walk/auto", "true")).lower() == "true"); self.auto.toggled.connect(lambda on: set_value("roll_walk/auto", "true" if on else "false")); low.addWidget(self.auto)
        undo = QPushButton("Undo the last (Ctrl+Z)"); undo.setAutoDefault(False); undo.clicked.connect(self.undo); low.addWidget(undo); low.addStretch(); lay.addLayout(low)
        for keys, fn in (("Return", self.right), ("Enter", self.right), ("E", self.fix), ("N", self.not_a_roll), ("S", self.skip), ("B", self.back), ("Space", self.play), ("Ctrl+Z", self.undo)):
            QShortcut(QKeySequence(keys), self, activated=fn)
        self.trail = []
        from .window_state import fit_screen, remember; fit_screen(self, 900, 620); remember(self)
        self.next()

    # ---- where it is ----
    def next(self, after=None):
        """The next one left, from where it stands; from the start again when the end is reached."""
        left, t = entries(self.finder), after if after is not None else self.at
        open_ = [e for e in left if e["key"] not in self.skipped]
        later = open_ if t is None else [e for e in open_ if (e["t"], e["key"]) > t] if isinstance(t, tuple) else [e for e in open_ if e["t"] >= t]
        self.show_entry((later or open_ or [None])[0], left)

    def show_entry(self, e, left=None):
        left = entries(self.finder) if left is None else left
        if e is None and left:
            e = next((x for x in left if x["key"] not in self.skipped), None)
        self.now = e
        pct, done, of = getattr(self.finder, "_progress_figures", (0, 0, 0)); more = sum("cand" in x for x in left)
        self.count.setText(f"✓ {done} of {of} checked  ·  {len(left)} left here" + (f", {more} of them may be missing rolls" if more else "") + (f"  ·  {len(self.skipped)} skipped" if self.skipped else ""))
        self.bar.setRange(0, max(1, of)); self.bar.setValue(done)
        for b in (self.play_btn, self.not_btn, self.fix_btn, self.skip_btn, self.right_btn):
            b.setEnabled(e is not None)
        if e is None:
            others = len(getattr(self.finder, "other_numbers", []))
            self.title.setText(f"Every roll is answered. {others} more lines have a number that was taken as no roll (feet, levels, time…): Possible rolls, Every other number said, lists them." if not self.skipped else f"Only the {len(self.skipped)} you skipped are left: close and open this again for those."); self.doubt.hide(); self.lines.clear(); return
        self.at = (e["t"], e["key"]); when = self.finder.fmt_time(e["t"])[:8]
        if "cand" in e:
            c = e["cand"]; kind = c.get("probably") or "a roll"
            who = c.get("who") or (self.finder.ctx.who(c["speaker_id"]) if c.get("speaker_id") else "")
            number = "number not said" if c.get("number") is None else str(c["number"])
            self.title.setText(f"{when}  Missing? {kind}, {who or 'nobody known'}: {number}"); why = c.get("why") or ""
            from .roll_finder_dialog import why_with_ask
            why = why_with_ask(c, self.finder.fmt_time); self.right_btn.setText("Add it… (Enter)"); self.not_btn.setText("Not a roll (N)"); self.fix_btn.hide()
        else:
            x = e["row"]; self.title.setText(f"{when}  {self.finder.told(x)}")
            main, _h = self.finder._folder_main(x); why = [*self.finder._unsure(main)[1]]
            if x.get("role") == "initiative":
                why = [x["odd"]] if x.get("odd") else []
            why = "Look at: " + "; ".join(why) if why else ""; self.right_btn.setText("✓ Right (Enter)"); self.fix_btn.show()
            self.not_btn.setEnabled(x.get("role") != "initiative")
        self.doubt.setText(why); self.doubt.setVisible(bool(why))
        self._draw_lines()
        if self.auto.isChecked():
            QTimer.singleShot(0, self.play)

    def span(self):
        """(start, end) of it, with what led to it and what came of it, and the lines that are part of it."""
        e = self.now
        if "cand" in e:
            c = e["cand"]; t = c.get("trigger_start")
            return min(float(t), float(c["start"])) if t is not None else float(c["start"]) - 8, float(c["end"]) + 4, {c.get("edit_id")}
        x = e["row"]; _o, _p, children = self.finder._grouped(self.finder.all_rows); rows, todo = [x], [x]
        while todo:
            for y in children.get(todo.pop()["key"]) or []:
                rows.append(y); todo.append(y)
        a, b = min(float(y["start"]) for y in rows), max(float(y["end"]) for y in rows)
        return max(a, float(x["start"]) - 60) if x.get("role") != "initiative" else a, min(b, float(x["start"]) + 120), {y.get("edit_id") for y in rows}

    def _draw_lines(self):
        a, b, mine = self.span(); out = []
        for s in self.finder.segments:
            if a - 20 <= float(s["start"]) <= b + 20 and str(s.get("text") or "").strip():
                who = self.finder.ctx.who(s["speaker_id"]) if s.get("speaker_id") else "?"; words = f"{html.escape(self.finder.fmt_time(float(s['start']))[:8])}  <b>{html.escape(str(who))}:</b> {html.escape(str(s['text']))}"
                on = s.get("_edit_id") in mine
                out.append(f"<p style='margin:3px 0;{'' if on else 'color:#8b949e'}'><a href='{html.escape(str(s.get('_edit_id')))}' style='text-decoration:none;color:inherit'>{'▸ ' if on else '&nbsp;&nbsp;&nbsp;'}</a>{words}</p>")
        self.lines.setHtml("".join(out))

    def _line(self, url):
        s = next((s for s in self.finder.segments if str(s.get("_edit_id")) == url.toString()), None)
        if s and self.finder.play:
            self.finder.play(float(s["start"]), float(s["end"]))

    def play(self):
        if self.now and self.finder.play and self.isVisible():
            a, b, _m = self.span(); self.finder.play(max(0.0, a - 1), b + 1)

    # ---- the answers ----
    def _went(self):
        self.trail.append(self.now["key"]); self.skipped.discard(self.now["key"])

    def right(self):
        e = self.now
        if e is None:
            return
        if "cand" in e:
            return self.fix()
        twins = [k for k, line in uncounted(self.finder).items() if line and line == e["row"].get("edit_id")]   # the same line read twice: answered too
        self._went(); self.finder._set_checked(self.finder._with_rows_under(e["row"]) + [x for x in self.finder.all_rows if x["key"] in twins and not x.get("checked")], True); self.next(self.at)

    def not_a_roll(self):
        e = self.now
        if e is None:
            return
        if "cand" in e:
            self._went()
            with self.finder._one_step("a possible roll dismissed"):
                self.finder._dismiss_possible(e["cand"])
            self.finder.overrides = dict(self.finder.ctx.overrides()); self.next(self.at); return
        if e["row"].get("role") == "initiative":
            return
        from .roll_finder_dialog import IGNORE_REASONS
        menu = QMenu(self)
        for n, text in enumerate(IGNORE_REASONS, 1):
            menu.addAction(f"&{n}  {text}").setData(text)
        chosen = menu.exec(self.not_btn.mapToGlobal(self.not_btn.rect().topLeft()))
        if chosen is not None:
            self.no_roll(chosen.data())

    def no_roll(self, reason):
        main, _h = self.finder._folder_main(self.now["row"]); self._went()
        value = "ignore" if main.get("result") or main["type"] == "taken" else "none"
        with self.finder._one_step("not a roll"):
            self.finder._set_choice(main["key"], "outcome", value); self.finder._set_choice(main["key"], "reason", reason)
            for y in self.finder._with_rows_under(self.now["row"]):
                self.finder._set_choice(y["key"], "checked", "1")
        self.finder._rebuild(); self.next(self.at)

    def fix(self):
        e, d = self.now, self.finder
        if e is None:
            return
        d._add_dlg = None
        if "cand" in e:
            d._accept_possible(e["cand"]); dlg = d._add_dlg
        elif e["row"]["type"] == "taken":
            seg = next((s for s in d.segments if s.get("_edit_id") == e["row"].get("edit_id")), None)
            dlg = None
            if seg is not None:
                x = e["row"]; d._add_roll(seg, guess={"check": "DM attack", "who": x["target"], "damage": x["taken"]["amount"], "target": x.get("vs") or "", "outcome": "pass", "lines": {"roll": seg["_edit_id"], "damage": [seg["_edit_id"]]}}); dlg = d._add_dlg
        else:
            dlg = d._edit_row(e["row"]) or d._add_dlg
        if dlg is not None:
            dlg.accepted.connect(lambda: QTimer.singleShot(0, self._fixed))   # after the roll finder has saved it

    def _fixed(self):
        e = self.now
        if e is None:
            return
        self._went(); d = self.finder
        x = next((y for y in d.all_rows if y["key"] == e["key"]), None)
        if x is not None and "row" in e and not x.get("checked"):   # what you put right is right
            d._set_checked(d._with_rows_under(x), True)
        self.next(self.at)

    def skip(self):
        if self.now:
            self.skipped.add(self.now["key"]); self.next(self.at)

    def back(self):
        while self.trail:
            key = self.trail.pop(); x = next((y for y in self.finder.all_rows if y["key"] == key), None)
            if x is not None:
                self.show_entry({"t": float(x["start"]), "key": key, "row": x}); return

    def undo(self):
        self.finder._undo_last_choice(); self.back() if self.trail else self.next(self.at)
