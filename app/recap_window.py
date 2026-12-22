"""v2.86: the recap a model on this PC wrote from the points you kept (What happened → ✍ Recap from kept points).

It is a suggestion: every sentence shows the time of its point and a ⚑ when something in it is not in that point. What you change
is saved at once with the session (not in the transcript). It goes in the Obsidian session note only when you tick that."""
import datetime
import json
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog, QHeaderView, QLabel, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from . import recap as rc
from .points_text import clock

TIME, TEXT, FLAG = range(3)


def key(recording_id):
    return f"recap|{recording_id}"


def saved(db, recording_id):
    """{"lines": [{"start", "text"; "mine" when you wrote it}], "model", "when", "points", "in_note", "edited"} or None."""
    try:
        d = json.loads(db.meta_get(key(recording_id)) or "null")
        return d if isinstance(d, dict) and isinstance(d.get("lines"), list) else None
    except (ValueError, AttributeError):
        return None


def for_note(db, recording_id):
    """The markdown for the session note; "" when there is none or you did not tick it."""
    d = saved(db, recording_id)
    text = rc.as_text(d["lines"]) if d and d.get("in_note") else ""
    return f"{text}\n\n_From the points you kept, written by a model on this PC ({d.get('model') or 'unknown'})._" if text else ""


def stale(db, recording_id):
    """How many sentences of a recap that goes in the note have a point you changed or no longer keep. Your own sentences are not counted."""
    d = saved(db, recording_id)
    if not d or not d.get("in_note"):
        return 0
    kept = [p for p in db.session_points(recording_id) if p["state"] == "kept"]
    return sum(1 for l in d["lines"] if not l.get("mine") and l.get("of") and not any(p["id"] == l.get("id") and " ".join(p["text"].split()) == l["of"] for p in kept))


class RecapWorker(QObject):
    """make() -> a model to use in a with block (local_model.LocalModel), which has ask(text) and stop().
    finished: recap.write()'s answer with "seconds", or {"stopped": True}."""
    progress = Signal(int, int, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, make, points, party=()):
        super().__init__()
        self.make, self.points, self.party = make, [dict(p) for p in points], list(party)
        self._stop, self._model = threading.Event(), None

    def stop(self):
        self._stop.set()
        model = self._model
        if model is not None:
            model.stop()

    abandon = stop

    def run(self):
        began = time.time()
        try:
            self.progress.emit(0, 0, "Starting the model on this PC… (about 15 seconds the first time)")
            self._model = self.make()
            if self._stop.is_set():
                self._model.stop()
            with self._model as model:
                def tell(i, n, what):
                    if self._stop.is_set():
                        raise InterruptedError
                    self.progress.emit(i, n, f"Recap from {len(self.points)} points: {what}… ({i + 1} of {n})")
                answer = rc.write(self.points, model.ask, self.party, tell)
            self.finished.emit({"stopped": True} if self._stop.is_set() else dict(answer, seconds=round(time.time() - began)))
        except Exception as e:
            if self._stop.is_set() or getattr(self._model, "gave_way", False):
                self.finished.emit({"stopped": True, "gave_way": bool(getattr(self._model, "gave_way", False))})
            else:
                self.failed.emit(str(e))


class RecapDialog(QDialog):
    def __init__(self, db, recording_id, points, again, play=None, go_to_time=None, session="", parent=None):
        """points() -> the points you kept, as they are now; again() writes a new recap (the owner of the model does it)."""
        super().__init__(parent)
        self.db, self.recording_id, self.points, self.again, self.play, self.go_to_time = db, recording_id, points, again, play, go_to_time
        self.data, self._filling = {}, False
        self.setWindowTitle("Recap" + (f": {session}" if session else ""))
        from .window_state import fit_screen
        fit_screen(self, 1000, 620)
        lay = QVBoxLayout(self)
        self.intro = QLabel(); self.intro.setWordWrap(True)
        from .theme import tone
        tone(self.intro, "dim"); lay.addWidget(self.intro)
        self.table = QTableWidget(0, 3); self.table.setHorizontalHeaderLabels(["Time", "Recap (double-click to change)", "⚑ Check"])
        h = self.table.horizontalHeader(); h.resizeSection(TIME, 80); h.resizeSection(FLAG, 240); h.setStretchLastSection(False)
        h.setSectionResizeMode(TEXT, QHeaderView.Stretch); self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.itemChanged.connect(self._edited); lay.addWidget(self.table, 1)
        self._fit = QTimer(self); self._fit.setSingleShot(True); self._fit.setInterval(120); self._fit.timeout.connect(self.table.resizeRowsToContents)
        h.sectionResized.connect(lambda c, *_: self._fit.start() if c in (TEXT, FLAG) else None)
        self.note_box = QCheckBox("Put this recap in the Obsidian session note")
        self.note_box.setToolTip("At the next Export to Obsidian the recap gets a part of its own, “Recap from your points”. What you wrote under Recap yourself is never touched.")
        self.note_box.toggled.connect(self._in_note); lay.addWidget(self.note_box)
        from .flow_layout import FlowLayout
        row = FlowLayout()
        for label, fn, tip in (
                ("▶ Play (Space)", self._play, "Play the recording at the sentence's point."),
                ("Go to", self._go, "Go to that place in the editor."),
                ("✕ Remove (Del)", self.remove, "Take the selected sentences out of the recap. The points stay."),
                ("Copy", self.copy, "Copy the recap as text, without the times."),
                ("Write again…", self._again, "Ask the model again, with the points you have kept now. It takes the place of this recap.")):
            b = QPushButton(label); b.setToolTip(tip); b.setAutoDefault(False); b.clicked.connect(lambda _=False, f=fn: f()); row.addWidget(b)
        lay.addLayout(row)
        for k, fn in (("Space", self._play), ("Delete", self.remove)):
            QShortcut(QKeySequence(k), self.table, activated=fn, context=Qt.WidgetShortcut)
        self.refill()
        from .window_state import remember, separate
        remember(self, layout=286); separate(self)
        from .notices import attach
        attach(self)

    def showEvent(self, event):
        super().showEvent(event); self._fit.start()

    def _note(self, text):
        from .notices import notify
        notify(text, self)

    def refill(self, row=0):
        self.data = saved(self.db, self.recording_id) or {"lines": []}
        kept = self.points()
        self.lines = [dict(l, doubt=rc.check(l, kept) if not l.get("mine") else "") for l in self.data["lines"]]
        flags = sum(bool(l["doubt"]) for l in self.lines)
        self.intro.setText(f"{self.data.get('model') or 'A model on this PC'} chose these from the {self.data.get('points', 0)} points you kept and put them in the past tense. It can choose badly or change a "
                           "meaning: read it once. "
                           + (f"{flags} sentence(s) with a ⚑ do not match their point: a name, a number, or the point itself was changed." if flags
                              else "Every name and number is in the point at that time."))
        self._filling = True
        self.table.setRowCount(len(self.lines))
        for r, l in enumerate(self.lines):
            for c, text in ((TIME, clock(l["start"])), (TEXT, l["text"]), (FLAG, ("⚑ " + l["doubt"]) if l["doubt"] else "")):
                it = QTableWidgetItem(text)
                if c != TEXT:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.table.setItem(r, c, it)
        self.table.resizeRowsToContents()
        self.note_box.setChecked(bool(self.data.get("in_note")))
        self._filling = False
        if self.lines:
            self.table.setCurrentCell(max(0, min(row, len(self.lines) - 1)), TEXT)

    def _change(self, fn):
        """fn(the recap as it is saved now) changes it and says whether it could. The same session can be open twice (two transcript versions):
        what the other window changed stays."""
        now = saved(self.db, self.recording_id)
        if now is not None and fn(now):
            self.db.meta_set(key(self.recording_id), json.dumps(now, ensure_ascii=False)); self.data = now
        else:
            self._note("Not changed: this recap was changed in another window. It is shown again as it is now.")

    @staticmethod
    def _find(now, line):
        return next((l for l in now["lines"] if l["start"] == line["start"] and l["text"] == line["text"]), None)

    def _edited(self, item):
        if self._filling or item.column() != TEXT or not 0 <= item.row() < len(self.data["lines"]):
            return
        text, old = " ".join(item.text().split()), self.data["lines"][item.row()]

        def put(now):
            l = self._find(now, old)
            if l is not None:
                l["text"], l["mine"], now["edited"] = text, True, True   # your words are not doubted
            return l is not None
        if text and text != old["text"]:
            self._change(put)
        row = item.row(); QTimer.singleShot(0, self, lambda: self.refill(row))   # after the cell's own editing is finished

    def _in_note(self, on):
        if not self._filling:
            self._change(lambda now: now.update(in_note=bool(on)) or True)
            self._note("It goes in the note at the next Export to Obsidian." if on else "It stays out of the note from the next Export to Obsidian on.")

    def _selected(self):
        return [r for r in sorted({i.row() for i in self.table.selectedIndexes()}) if r < len(self.lines)]

    def remove(self):
        picked = self._selected()
        if picked:
            gone = [self.data["lines"][r] for r in picked]

            def take(now):
                found = [self._find(now, l) for l in gone]
                now["lines"] = [l for l in now["lines"] if not any(l is f for f in found)]; now["edited"] = True
                return all(f is not None for f in found)
            self._change(take); self.refill(picked[0])

    def _play(self):
        picked = self._selected()
        if picked and self.play:
            start = self.lines[picked[0]]["start"]; self.play(start, start + 12)

    def _go(self):
        picked = self._selected()
        if picked and self.go_to_time:
            self.go_to_time(self.lines[picked[0]]["start"])

    def copy(self):
        QApplication.clipboard().setText(rc.as_text(self.lines)); self._note("Recap copied.")

    def _again(self):
        if self.data.get("edited") and QMessageBox.question(self, "Write the recap again?", "You changed this recap. A new one takes its place, and your changes to it are lost.\n\nWrite it again?",
                                                            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.again()


def keep_answer(db, recording_id, answer, model):
    """A new recap into the database; whether it goes in the note stays as you had it."""
    old = saved(db, recording_id) or {}
    db.meta_set(key(recording_id), json.dumps({"lines": [{k: l[k] for k in ("start", "text", "id", "of") if k in l} for l in answer["lines"]], "model": model, "points": answer["points"],
                                               "when": f"{datetime.datetime.now():%Y-%m-%d %H:%M}", "in_note": bool(old.get("in_note")), "edited": False}, ensure_ascii=False))
