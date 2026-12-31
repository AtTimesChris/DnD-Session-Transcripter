"""v2.135: Player Assignment → Who was in which session…: a table of the sessions and the players, each cell the character played there or "Not there"."""
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHeaderView, QLabel, QTableWidget, QVBoxLayout

from . import people as pp
from .activity_log import result
from .theme import tone

AWAY = "Not there"


class SessionCastWindow(QDialog):
    def __init__(self, db, campaign_id, people, characters=(), parent=None):
        super().__init__(parent)
        self.db, self.campaign_id = db, campaign_id
        self.setWindowTitle("Who was in which session")
        from .window_state import fit_screen; fit_screen(self, 1100, 600)
        layout = QVBoxLayout(self)
        about = QLabel("Players and the DM count as there in every session, with the character they play now, until you say otherwise here. A guest counts where a transcript names them. "
                       "What you choose for a session also holds in its roll finder.")
        about.setWordWrap(True); layout.addWidget(about)
        self.people = [p for p in people if not p["hidden"]]
        self.sessions, self.cells = pp.attendance(db, campaign_id, self.people)
        self.table = QTableWidget(len(self.sessions), len(self.people)); self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setHorizontalHeaderLabels([p["player"] + (" (DM)" if p["role"] == "DM" else "") for p in self.people])
        self.table.setVerticalHeaderLabels([s["title"] for s in self.sessions])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch if len(self.people) < 7 else QHeaderView.ResizeToContents)
        unheard = {}
        for r, s in enumerate(self.sessions):
            for c, p in enumerate(self.people):
                cell = self.cells[s["id"], p["player"].casefold()]; box = QComboBox()
                own = [cell["character"], cell["auto"][1], p["character"], *pp._parts(p["other_characters"])]
                names = list(dict.fromkeys(n for n in (*own, *characters) if n)) if p["role"] in pp.PLAYS or cell["character"] else []
                for n in names or [""]:
                    box.addItem("✓ " + (n or "there"), (True, n))
                if names and not cell["auto"][1]:
                    box.insertItem(0, "✓ there", (True, ""))
                box.addItem(AWAY, (False, ""))
                self._show(box, (cell["here"], cell["character"] if cell["here"] else ""))
                if cell["here"] and not cell["heard"]:
                    unheard.setdefault(p["player"], []).append(s["title"])
                box.setToolTip("A transcript of this session names this player." if cell["heard"] else "No transcript of this session names this player.")
                self.table.setCellWidget(r, c, box)
        layout.addWidget(self.table, 1)
        note = tone(QLabel("Counted as there, though no transcript names them yet: " + "; ".join(f"{who} in {', '.join(t)}" for who, t in unheard.items()) + "." if unheard else
                           "Everybody counted as there is named in a transcript of that session."), "dim")
        note.setWordWrap(True); layout.addWidget(note); self.note = note
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel); buttons.accepted.connect(self.save); buttons.rejected.connect(self.reject); layout.addWidget(buttons)

    @staticmethod
    def _show(box, value):
        box.setCurrentIndex(next((i for i in range(box.count()) if tuple(box.itemData(i)) == tuple(value)), 0))

    def save(self):
        """Only what differs from what the program works out by itself is kept, so a later change still reaches the rest. v2.153: an earlier
        character of the player is kept too, also when the transcript names it (elsewhere a session without a row has today's character); another name in a
        transcript only when you chose it: it may be a mistake Player Assignment offers to put right."""
        stored = self.db.session_cast(self.campaign_id)
        rows, today = {}, {p.casefold(): str(c or "").casefold() for p, c in self.db.player_characters(self.campaign_id).items()}
        for r, s in enumerate(self.sessions):
            for c, p in enumerate(self.people):
                here, name = self.table.cellWidget(r, c).currentData(); auto = self.cells[s["id"], p["player"].casefold()]["auto"]
                who = p["player"].strip().casefold(); was = self.cells[s["id"], who]
                chosen = (here, name) != (was["here"], was["character"] if was["here"] else "") or stored.get((s["id"], who)) == (True, name)
                earlier = name.casefold() in {x.casefold() for x in pp._parts(p["other_characters"])}
                other = here and name and today.get(who, "") not in ("", name.casefold()) and (chosen or earlier)
                rows[s["id"], p["player"]] = None if (here, name) == (auto[0], auto[1] if auto[0] else "") and not other else (here, name)
        self.db.save_session_cast(rows)
        result("Who was in which session saved", f"{sum(v is not None for v in rows.values())} set by hand")
        self.accept()
