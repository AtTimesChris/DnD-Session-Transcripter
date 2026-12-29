"""v2.77: the Events window (per session) and the Quests window (per campaign), opened from the editor's ⋯ More.
Non-modal; they read the editor through callbacks and close with it."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .events import STATUSES, clock, fights_to_name, quest_hints, quest_points
from .theme import tone


def _finish(win):
    from .window_state import remember, separate
    remember(win); separate(win)
    from .notices import attach
    attach(win)


class EventsDialog(QDialog):
    """Events of one session: stretches with a title (from the selected lines, or a fight to name)."""

    def __init__(self, db, recording_id, selected_span, roll_rows, play=None, go_to_time=None, session="", parent=None):
        super().__init__(parent)
        self.db, self.recording_id, self.selected_span, self.roll_rows = db, recording_id, selected_span, roll_rows
        self.play, self.go_to_time = play, go_to_time
        self.setWindowTitle("Events" + (f": {session}" if session else "")); from .window_state import fit_screen; fit_screen(self, 900, 560)
        lay = QVBoxLayout(self)
        intro = QLabel("An event is a stretch of the session with a title (\"The fight at the brewery\"). In the Obsidian session "
                       "note each event is a heading with the quotes and rolls inside it. Select lines in the editor, then "
                       "\"From the selected lines\"; or name a fight the roll log found.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        box = QGroupBox("Events"); bl = QVBoxLayout(box)
        self.table = QTableWidget(0, 4); self.table.setHorizontalHeaderLabels(["From", "To", "Title", "Note"])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents); h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.Stretch); h.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.itemChanged.connect(self._edited)
        bl.addWidget(self.table, 1)
        row = QHBoxLayout()
        for label, fn, tip in (("＋ From the selected lines", self.add_from_selection, "A new event from the first to the last selected line in the editor."),
                               ("▶ Play", self._play, "Play the event from its start."),
                               ("Go to", self._go, "Go to the event's start in the editor."),
                               ("Remove", self._remove, "Remove the event (the transcript is not touched).")):
            b = QPushButton(label); b.setToolTip(tip); b.clicked.connect(fn); row.addWidget(b)
        row.addStretch(); bl.addLayout(row)
        lay.addWidget(box, 2)
        fbox = QGroupBox("Fights to name (from the roll log)"); fl = QVBoxLayout(fbox)
        self.fights = QTableWidget(0, 3); self.fights.setHorizontalHeaderLabels(["From", "To", "Found"])
        self.fights.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.fights.setEditTriggers(QAbstractItemView.NoEditTriggers); self.fights.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.fights.cellDoubleClicked.connect(lambda *_: self.add_from_fight())
        fl.addWidget(self.fights, 1)
        b = QPushButton("Make an event of this fight…"); b.clicked.connect(self.add_from_fight); fl.addWidget(b, 0, Qt.AlignLeft)
        lay.addWidget(fbox, 1)
        self.refill()
        _finish(self)

    def refill(self):
        self._filling = True
        self.events = self.db.session_events(self.recording_id)
        self.table.setRowCount(len(self.events))
        for i, e in enumerate(self.events):
            for c, v in enumerate((clock(e["start"]), clock(e["end"]), e["title"], e["note"])):
                it = QTableWidgetItem(v)
                if c < 2:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.table.setItem(i, c, it)
        self.todo = fights_to_name(self.roll_rows() if callable(self.roll_rows) else self.roll_rows, self.events)
        self.fights.setRowCount(len(self.todo))
        for i, f in enumerate(self.todo):
            for c, v in enumerate((clock(f["start"]), clock(f["end"]), f["title"])):
                self.fights.setItem(i, c, QTableWidgetItem(v))
        self._filling = False

    def _current(self):
        r = self.table.currentRow()
        return self.events[r] if 0 <= r < len(self.events) else None

    def _edited(self, item):
        if getattr(self, "_filling", False) or not (0 <= item.row() < len(self.events)):
            return
        e = self.events[item.row()]
        if item.column() == 2 and item.text().strip():
            self.db.update_session_event(e["id"], title=item.text().strip())
        elif item.column() == 3:
            self.db.update_session_event(e["id"], note=item.text())

    def _ask_title(self, suggested):
        text, ok = QInputDialog.getText(self, "Event", "Title of the event:", text=suggested)
        return text.strip() if ok and text.strip() else None

    def add_from_selection(self):
        from .notices import notify
        span = self.selected_span() if callable(self.selected_span) else None
        if not span:
            notify("Select one or more lines in the editor first.", self); return
        title = self._ask_title("")
        if title:
            self.db.add_session_event(self.recording_id, span[0], span[1], title)
            self.refill()

    def add_from_fight(self):
        r = self.fights.currentRow()
        if not (0 <= r < len(self.todo)):
            return
        f = self.todo[r]
        title = self._ask_title(f["title"])
        if title:
            self.db.add_session_event(self.recording_id, f["start"], f["end"], title)
            self.refill()

    def _play(self):
        e = self._current()
        if e and self.play:
            self.play(float(e["start"]), float(e["end"]))

    def _go(self):
        e = self._current()
        if e and self.go_to_time:
            self.go_to_time(float(e["start"]))

    def _remove(self):
        e = self._current()
        if e:
            self.db.delete_session_event(e["id"])
            self.refill()


class QuestsDialog(QDialog):
    """Quests of one campaign, with suggestions from this session's DM lines and its points (What happened)."""

    def __init__(self, db, campaign_id, recording_id, lines_fn, dm_ids, names, go_to_time=None, session="", parent=None):
        super().__init__(parent)
        self.db, self.campaign_id, self.recording_id = db, campaign_id, recording_id
        self.session = session
        self.lines_fn, self.dm_ids, self.names, self.go_to_time = lines_fn, set(dm_ids or ()), list(names or ()), go_to_time
        self.setWindowTitle("Quests"); from .window_state import fit_screen; fit_screen(self, 1150, 820)
        lay = QVBoxLayout(self)
        intro = QLabel("The campaign's quests. A quest started and finished in one session shows only in that session's note; "
                       "open ones are listed in every session note. Suggestions are lines where the DM asks for something and "
                       "names a Campaign name, and points of What happened. Points you kept that speak of an open quest are listed as news of it; "
                       "nothing is added or changed by itself.")
        intro.setWordWrap(True); tone(intro, "dim"); lay.addWidget(intro)
        box = QGroupBox("Quests"); bl = QVBoxLayout(box)
        self.table = QTableWidget(0, 5); self.table.setHorizontalHeaderLabels(["Quest", "Given by", "Status", "Started", "Notes"])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch); h.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows); self.table.itemChanged.connect(self._edited)
        bl.addWidget(self.table, 1)
        row = QHBoxLayout()
        for label, fn in (("＋ New quest…", lambda: self.add_quest()), ("Remove", self._remove)):
            b = QPushButton(label); b.clicked.connect(fn); row.addWidget(b)
        row.addStretch(); bl.addLayout(row)
        lay.addWidget(box, 2)
        sbox = QGroupBox(f"Suggestions from {session or 'this session'}"); sl = QVBoxLayout(sbox)
        self.sug = QTableWidget(0, 3); self.sug.setHorizontalHeaderLabels(["Time", "Name", "Line or point"])
        self.sug.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.sug.setEditTriggers(QAbstractItemView.NoEditTriggers); self.sug.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sug.cellDoubleClicked.connect(lambda r, _c: self._go_sug(r))
        sl.addWidget(self.sug, 1)
        b = QPushButton("Add as a quest…"); b.clicked.connect(self.add_from_suggestion); sl.addWidget(b, 0, Qt.AlignLeft)
        lay.addWidget(sbox, 1)
        # v2.83: kept points that speak of an open quest
        self.news_box = QGroupBox("News of your quests (points you kept)"); nl = QVBoxLayout(self.news_box)
        self.news_table = QTableWidget(0, 4); self.news_table.setHorizontalHeaderLabels(["Time", "Quest", "Looks", "Point"])
        nh = self.news_table.horizontalHeader(); nh.resizeSection(1, 260); nh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.news_table.setEditTriggers(QAbstractItemView.NoEditTriggers); self.news_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.news_table.cellDoubleClicked.connect(lambda r, _c: self._go_news(r))
        nl.addWidget(self.news_table, 1)
        nrow = QHBoxLayout()
        for label, fn, tip in (("Add to its notes", lambda: self.accept_news(False), "Adds the selected points to their quest's notes. The status stays as it is."),
                               ("Add and set the status", lambda: self.accept_news(True), "Adds the selected points to the notes, and sets the quest to Done or "
                                                                                       "Dropped where Looks says so. You can change it back under Status."),
                               ("Not about this quest", self.refuse_news, "Takes the selected points out of this list; they are not offered for that quest again.")):
            b = QPushButton(label); b.setToolTip(tip); b.setAutoDefault(False); b.clicked.connect(lambda _=False, f=fn: f()); nrow.addWidget(b)
        nrow.addStretch(); nl.addLayout(nrow)
        lay.addWidget(self.news_box, 1)
        self.refill()
        _finish(self)

    def _refused(self):
        import json
        try:
            return list(json.loads(self.db.meta_get(f"quest_news_no|{self.campaign_id}") or "[]"))
        except (AttributeError, ValueError):
            return []

    def _find_news(self):
        from .quest_news import quest_news
        if not self.quests or not hasattr(self.db, "session_points"):
            return []
        points = self.db.session_points(self.recording_id)
        if not any(p["state"] == "kept" for p in points):
            return []
        order = [r["id"] for r in self.db.recordings(self.campaign_id)]
        pc = self.db.player_characters(self.campaign_id) or {}
        texts = [p["text"] for rid in order for p in self.db.session_points(rid) if p["state"] != "dismissed"]
        return quest_news(points, self.quests, self.recording_id, [*pc, *pc.values()], order, self._refused(), texts)

    def _picked_news(self):
        rows = sorted({i.row() for i in self.news_table.selectedIndexes()})
        return [self.news[r] for r in rows if r < len(self.news)]

    def accept_news(self, with_status):
        from .activity_log import result as log_result
        from .notices import notify
        from .quest_news import note_with
        picked = self._picked_news()
        if not picked:
            notify("Select the points to add first.", self); return
        ended = 0
        for n in picked:
            q = next((q for q in self.db.quests(self.campaign_id) if q["id"] == n["quest_id"]), None)   # read again: two points of one quest
            if q is None:
                continue
            here = q["started_recording"] == self.recording_id
            fields = {"notes": note_with(q["notes"], n["start"], n["text"], "" if here else self.session)}
            if with_status and n["looks"] != "Open":
                fields.update(status=n["looks"], finished_recording=self.recording_id); ended += 1
            self.db.update_quest(q["id"], **fields)
        log_result("Quest news", f"{len(picked)} added to notes", f"{ended} status set")
        self.refill()
        notify(f"{len(picked)} point(s) added to the notes" + (f", {ended} quest status(es) set." if ended else "."), self)

    def refuse_news(self):
        import json
        from .quest_news import refusal
        picked = self._picked_news()
        if picked:
            no = [*self._refused(), *(refusal(n["quest_id"], n["text"]) for n in picked)]
            self.db.meta_set(f"quest_news_no|{self.campaign_id}", json.dumps(list(dict.fromkeys(no))))
            self.refill()

    def _go_news(self, r):
        if 0 <= r < len(self.news) and self.go_to_time:
            self.go_to_time(self.news[r]["start"])

    def refill(self):
        self._filling = True
        self.quests = self.db.quests(self.campaign_id)
        self.table.setRowCount(len(self.quests))
        for i, q in enumerate(self.quests):
            for c, v in ((0, q["name"]), (1, q["giver"]), (4, q["notes"])):
                self.table.setItem(i, c, QTableWidgetItem(v))
            here = q["started_recording"] == self.recording_id
            it = QTableWidgetItem("this session" if here else ("earlier" if q["started_recording"] else ""))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable); self.table.setItem(i, 3, it)
            box = QComboBox(); box.addItems(list(STATUSES)); box.setCurrentText(q["status"] or "Open")
            box.currentTextChanged.connect(lambda s, qid=q["id"]: self._status(qid, s))
            self.table.setCellWidget(i, 2, box)
        try:
            lines = list(self.lines_fn() or [])
        except Exception:
            lines = []
        self.hints = quest_hints(lines, self.dm_ids, self.names, taken=[q["name"] for q in self.quests])
        if hasattr(self.db, "session_points"):   # v2.83: what the points tell comes first: it reads as a quest already
            self.hints = quest_points(self.db.session_points(self.recording_id), [q["notes"] for q in self.quests]) + self.hints
        self.sug.setRowCount(len(self.hints))
        for i, s in enumerate(self.hints):
            for c, v in enumerate((clock(s["start"]), s["name"], s["text"])):
                self.sug.setItem(i, c, QTableWidgetItem(v))
        self.news = self._find_news(); self.news_table.setRowCount(len(self.news)); self.news_box.setVisible(bool(self.news))
        for i, n in enumerate(self.news):
            for c, v in enumerate((clock(n["start"]), n["quest"], {"Open": "moved on"}.get(n["looks"], n["looks"]), n["text"])):
                it = QTableWidgetItem(v); it.setToolTip(v); self.news_table.setItem(i, c, it)
        self._filling = False

    def _status(self, qid, status):
        fields = {"status": status}
        if status in ("Done", "Dropped"):
            fields["finished_recording"] = self.recording_id
        self.db.update_quest(qid, **fields)

    def _edited(self, item):
        if getattr(self, "_filling", False) or not (0 <= item.row() < len(self.quests)):
            return
        key = {0: "name", 1: "giver", 4: "notes"}.get(item.column())
        if key and (key != "name" or item.text().strip()):
            self.db.update_quest(self.quests[item.row()]["id"], **{key: item.text().strip()})

    def add_quest(self, name="", giver="", start=0.0, notes=""):
        text, ok = QInputDialog.getText(self, "New quest", "Quest:", text=name)
        if ok and text.strip():
            self.db.add_quest(self.campaign_id, text.strip(), giver, self.recording_id, start, notes)
            self.refill()

    def add_from_suggestion(self):
        r = self.sug.currentRow()
        if 0 <= r < len(self.hints):
            s = self.hints[r]
            if s.get("point"):   # v2.83: a point reads as a quest: its words are the name to shorten, its person the giver
                pc = self.db.player_characters(self.campaign_id) or {} if hasattr(self.db, "player_characters") else {}
                giver = "" if s["name"] in ("?", "Party", "DM", *pc.values()) else s["name"]
                self.add_quest(name=s["text"].rstrip(".")[:90], giver=giver, start=s["start"], notes=f"{clock(s['start'])}: {s['text']}")
            else:
                self.add_quest(name=s["name"], start=s["start"], notes=f"{clock(s['start'])}: {s['text'][:200]}")

    def _go_sug(self, r):
        if 0 <= r < len(self.hints) and self.go_to_time:
            self.go_to_time(self.hints[r]["start"])

    def _remove(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.quests):
            self.db.delete_quest(self.quests[r]["id"])
            self.refill()
