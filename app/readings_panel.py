"""v2.90: the strip under the lines with other readings of the selected line (other_readings.py), and the reader's life in one editor."""
import json
import threading
import time

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from . import other_readings as o
from .activity_log import result
from .local_model import goes_first
from .theme import tone

AHEAD = 8


def kept_for(db, run_id):
    """The readings kept with one transcript version."""
    try:
        return json.loads(db.meta_get(f"readings|{run_id}") or "{}")
    except Exception:
        return {}


def keep(db, run_id, news):
    """Add to what is kept (the editor and Prepare other readings may both have listened). -> everything kept"""
    everything = {**kept_for(db, run_id), **news}
    db.meta_set(f"readings|{run_id}", json.dumps(everything, ensure_ascii=False))
    return everything


class ReadingsWorker(QObject):
    """v2.95: a whole session, without the editor, for the main window. Stopped halfway, what was heard is kept."""
    progress = Signal(str)
    part = Signal(str)       # JSON {id: reading}, every minute or so
    finished = Signal(str)   # JSON {"lines", "stopped", "seconds"}
    failed = Signal(str)

    def __init__(self, reader, jobs, title, load=None, listen=None):
        super().__init__()
        self.reader, self.jobs, self.title, self._listen, self._load = reader, jobs, title, listen or o.listen, load or reader._whisper
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    cancel = stop

    def stopped(self):
        return self._stop.is_set()

    @goes_first
    def run(self):
        began, done, size, model = time.monotonic(), 0, 24 * o.BATCH, None
        try:
            self.progress.emit(f"{self.title}: loading Whisper…")
            model, wav = self._load()
            started = time.monotonic()
            for at in range(0, len(self.jobs), size):
                if self._stop.is_set():
                    break
                part = self.jobs[at:at + size]

                def say(_text, seen=[0]):
                    n = done + seen[0]; seen[0] += o.BATCH
                    left = (time.monotonic() - started) / n * (len(self.jobs) - n) / 60 if n >= 80 else len(self.jobs) * o.SECONDS_PER_LINE / 60
                    self.progress.emit(f"{self.title}: line {n + 1} of {len(self.jobs)}, about {max(1, round(left))} minute(s) left. Stop keeps what was heard.")
                got = self._listen(model, wav, part, self._stop.is_set, say)
                for j in part:
                    if j["id"] in got:
                        got[j["id"]]["c"] = o.context_key(j["said"])
                done += len(got)
                self.part.emit(json.dumps(got, ensure_ascii=False))
            self.finished.emit(json.dumps({"lines": done, "stopped": self._stop.is_set(), "seconds": round(time.monotonic() - began)}))
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            del model
            import gc
            gc.collect()


class ReadingsPanel(QFrame):
    """ed: the transcript editor. Only reads it, except apply(), which is your key or click."""

    def __init__(self, ed):
        super().__init__(ed)
        self.ed, self.reader, self.kept, self.now, self.better_ids = ed, None, None, [], set()
        self.setObjectName("segment"); self.setStyleSheet("QFrame#segment { border: 1px solid palette(mid); border-radius: 5px; }")
        layout = QVBoxLayout(self); layout.setContentsMargins(8, 4, 8, 4); layout.setSpacing(2)
        self.lines = []
        for n in range(o.SHOWN):
            label = QLabel(); label.setTextFormat(Qt.RichText); label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)   # a long line never widens the window
            label.linkActivated.connect(lambda _link, n=n: self.apply(n)); layout.addWidget(label); self.lines.append(label)
        row = QHBoxLayout(); self.state = tone(QLabel(), "dim"); self.state.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed); row.addWidget(self.state)
        layout.addLayout(row)
        self._poll = QTimer(self); self._poll.setInterval(200); self._poll.timeout.connect(self._look)
        self._ahead = QTimer(self); self._ahead.setSingleShot(True); self._ahead.setInterval(250); self._ahead.timeout.connect(self._ask_ahead)
        self._saved, self._dirty, self._total, self._heads, self._heard = 0.0, False, 0, {}, None
        self.hide()

    # ---- on and off
    def readings(self):
        if self.kept is None:
            self.kept = kept_for(self.ed.name_db, self.ed.run["id"])
        return self.kept

    def look_again(self):
        """More was listened to elsewhere (Transcript → Prepare other readings…)."""
        if self.reader is None:
            self.kept = None; self.show_line()

    def start(self):
        """Switch it on. "" when it runs, else why not."""
        ed = self.ed
        if self.reader is not None:
            return ""
        from . import local_model
        why = ed._voices_busy()   # no recording, or the graphics card is busy
        if why:
            return why
        if local_model.running():
            return "a recap is being written on the graphics card. Try again when it is done"
        if any(getattr(m, "reads_lines", False) and not m.stopping for m in local_model._UP):
            return "it is on in another editor. Switch it off there first"
        from .campaign_settings import settings_for
        from .config import load_config
        cfg = settings_for(load_config(), ed.name_db, ed.campaign_id)
        if cfg.get("whisper_device", "cuda") != "cuda":
            return "it needs Whisper on the graphics card (Audio settings)"
        self.readings()
        self.reader = self._make(ed.run["recording_id"], ed.audio_path, cfg.get("recordings_dir", "recordings"), cfg.get("whisper_model", "large-v3"), "cuda",
                                 cfg.get("whisper_compute_type", "float16"))
        try:
            self._prepare()
        except ValueError:
            self.reader = None
            return "a line has a time that cannot be read. Put it right first"
        self.state.setText("Loading Whisper…"); self.show()
        self.reader.start(); self._poll.start(); self.line_changed()
        result("Other readings on")
        return ""

    _make = staticmethod(o.Reader)

    def stop(self, wait=0):
        reader, self.reader = self.reader, None
        if reader is not None:
            reader.stop(wait); self._take(reader); result("Other readings off", f"{len(self.kept or {})} lines read")
        self._poll.stop(); self._save(); self.hide()

    def _save(self):
        if self._dirty and hasattr(self.ed.name_db, "meta_set"):
            self.kept = keep(self.ed.name_db, self.ed.run["id"], self.kept); self._dirty = False
        self._saved = time.monotonic()

    # ---- what to listen to
    def _prepare(self):
        """The names for each speaker (once), and every line whose words nobody has touched, from where you are on."""
        from .compare_logic import heard_words_index
        ed = self.ed; n = ed.table.rowCount()
        self._heard = heard_words_index(ed.raw_segments)
        rows = [ed._row_segment(r) for r in range(n)]
        self._heads = o.heads_for(ed.name_db, ed.campaign_id, rows, ed.speaker_map)
        at = max(0, ed.table.currentRow()); order = [*range(at, n), *range(at)]
        rest = [j for j in (o.line_job(rows, r, self._heads, self._heard) for r in order) if j and j["id"] not in self.kept]
        self._total = len(rest); self._begun = len(self.kept)
        self.reader.ask(rest=rest); self._count_better()

    def _job(self, row):
        """The listening for one line as the table reads now, or None (other_readings.line_job)."""
        first = max(0, row - o.LINES_BEFORE)
        return o.line_job([self.ed._row_segment(r) for r in range(first, row + 1)], row - first, self._heads, self._heard)

    def line_changed(self):
        """Another line is selected, or this one was changed."""
        self.show_line()
        if self.reader is not None:
            self._ahead.start()

    def _ask_ahead(self):
        """The lines shown next, the ones never read or read before you put the talk in front of them right."""
        ed, row = self.ed, self.ed.table.currentRow()
        if self.reader is None or row < 0:
            return
        want, r, seen = [], row, 0
        while r < ed.table.rowCount() and seen < AHEAD:
            if not ed.table.isRowHidden(r):
                seen += 1
                try:
                    j = self._job(r)
                except ValueError:   # a time still being typed
                    j = None
                if j:
                    k = self.kept.get(j["id"])
                    if k is None or k.get("text") != j["text"] or k.get("c") != o.context_key(j["said"]):
                        want.append(j)
            r += 1
        self.reader.ask(first=want)

    # ---- results
    def _look(self):
        if self.reader is not None:
            self._take(self.reader)

    def _take(self, reader):
        import queue
        news = False
        while True:
            try:
                what, value = reader.out.get_nowait()
            except queue.Empty:
                break
            if what == "read":
                self.kept.update(value); self._dirty = news = True
                for eid, k in value.items():
                    (self.better_ids.add if o.better(k, k["text"]) else self.better_ids.discard)(eid)
            elif what == "failed":
                self.ed._notify(f"Other readings stopped: {value}")
            elif what == "off" and self.reader is reader:   # it ended by itself
                self.reader = None; self._poll.stop(); self._save(); self.hide(); self.ed.readings_btn.setChecked(False)
                if value:
                    self.ed._notify("Other readings gave the graphics card to the run that just started. Switch it on again when that is done.")
            elif what == "on":
                news = True
        if news:
            self.show_line(); self._say()
            if time.monotonic() - self._saved > 60:
                self._save()

    def _say(self):
        left = max(0, self._total - (len(self.kept) - self._begun))
        self.state.setText((f"{left} lines of this session still to listen to" if left else "Every line that has Whisper's own words was listened to") +
                           f" · {len(self.better_ids)} where another reading fits the sound better (Show → Another reading fits better; start with the ones that matter)")

    def _count_better(self):
        self.better_ids = {eid for eid, k in self.readings().items() if o.better(k, k.get("text"))}

    def better_rows(self, done=()):
        """The ids for the list in Show: the line still reads as it was heard, another reading fits clearly better, and you did not say it is right."""
        ed, kept = self.ed, self.readings()
        return {eid for r in range(ed.table.rowCount()) for eid in [ed._row_edit_id(r)] if eid in kept and eid not in done and o.better(kept[eid], ed._row_text(r))}

    def rests_on(self):
        """v2.98: the ids of the lines a roll of your list or a point of What happened (not dismissed) rests on."""
        from bisect import bisect_left
        ed, db = self.ed, self.ed.name_db
        out = {str(i) for p in db.session_points(ed.run["recording_id"]) if p["state"] != "dismissed" for i in p["lines"]} if ed.run.get("recording_id") else set()
        rolls = sorted(float(x["start"]) for x in db.roll_log(ed.run["id"]) if x.get("start") is not None and x.get("kind") != "taken")
        for r in range(ed.table.rowCount()) if rolls else ():
            seg = ed._row_segment(r); k = bisect_left(rolls, float(seg["start"]) - 0.05)
            if k < len(rolls) and rolls[k] <= float(seg["end"]):
                out.add(seg["_edit_id"])
        return out

    def key_rows(self, done=()):
        """v2.94: those of better_rows that matter for the notes and the stats: another number, name or game word, or a line a roll of your list or a
        point of What happened rests on."""
        from .name_review import lowercase_vocabulary
        ed, db = self.ed, self.ed.name_db
        better = self.better_rows(done)
        if not better:
            return set()
        rows = [(ed._row_edit_id(r), ed._row_text(r)) for r in range(ed.table.rowCount())]
        names = [str(e["canonical_name"]) for e in db.campaign_dictionary_entries(ed.campaign_id)]
        names += [n for snap in db.character_snapshots(ed.campaign_id) for n in o.sheet_names(snap["summary"])]
        words = o.key_words(names, lowercase_vocabulary(t for _eid, t in rows))
        rests = self.rests_on()
        return {eid for eid, text in rows if eid in better and (eid in rests or o.matters(self.kept[eid], text, words))}

    # ---- the selected line
    def show_line(self):
        if self.isHidden() and self.reader is None:
            return
        row = self.ed.table.currentRow(); text = self.ed._row_text(row) if row >= 0 else ""
        kept = self.readings().get(self.ed._row_edit_id(row)) if row >= 0 else None
        self.now = o.for_line(kept, text)
        for n, label in enumerate(self.lines):
            if n < len(self.now):
                label.setText(f'<a href="{n}">Ctrl+{n + 1}</a>&nbsp;&nbsp;{o.marked(text, self.now[n])}'); label.setToolTip(self.now[n])
            else:
                label.setText("" if n or row < 0 else "<i>No other reading for this line.</i>" if kept else "<i>This line was not listened to yet, or you changed its words already.</i>")
                label.setToolTip("")

    def apply(self, n):
        """Your key (Ctrl+1, 2, 3) or click: the selected line gets this wording. One Ctrl+Z takes it back; Reviewed is not ticked."""
        ed, row = self.ed, self.ed.table.currentRow()
        self.show_line()   # what fits the line as it reads this moment
        if not self.isVisible() or row < 0 or n >= len(self.now):
            return False
        box = ed._cw(row, 3)
        if box is None:
            return False
        ed._undo_capture()
        box.setPlainText(self.now[n]); ed._undo_capture()
        ed.history.addItem(f"Other reading {n + 1} used")
        result("Other reading used", f"number {n + 1}")
        self.line_changed()
        return True
