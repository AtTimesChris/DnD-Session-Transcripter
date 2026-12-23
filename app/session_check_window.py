"""v2.96: the window of session_check.py, opened from the editor (✔ Check session)."""
import json

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import session_check as sc
from .activity_log import result
from .theme import tone


class SessionCheckWindow(QDialog):
    """count(): the numbers for session_check.steps. go(key, start): does that step in the editor."""
    notice_name = "Check session"

    def __init__(self, count, go, get_good, set_good, title="", parent=None):
        super().__init__(parent)
        self.count, self.go, self.get_good, self.set_good = count, go, get_good, set_good
        self.setWindowTitle(f"Check session · {title}" if title else "Check session"); self.resize(760, 430)
        layout = QVBoxLayout(self)
        self.head = QLabel(); self.head.setWordWrap(True); f = self.head.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 1); self.head.setFont(f); layout.addWidget(self.head)
        about = tone(QLabel("The steps in the order that saves most: each one makes the next shorter. Tick “Good enough” when you want to leave a step as it is."), "dim"); about.setWordWrap(True)
        layout.addWidget(about)
        box = QFrame(); self.grid = QGridLayout(box); self.grid.setContentsMargins(0, 4, 0, 4); self.grid.setHorizontalSpacing(12); self.grid.setVerticalSpacing(10); self.grid.setColumnStretch(2, 1)
        layout.addWidget(box, 1); self.rows = {}
        row = QHBoxLayout(); again = QPushButton("↻ Count again"); again.setAutoDefault(False); again.clicked.connect(self.refresh); row.addWidget(again); row.addStretch()
        close = QPushButton("Close"); close.setAutoDefault(False); close.clicked.connect(self.close); row.addWidget(close); layout.addLayout(row)
        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(150); self._timer.timeout.connect(self.refresh)
        self.refresh()
        from .window_state import remember, separate; remember(self); separate(self)
        from .notices import attach; attach(self)

    def refresh(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.steps = sc.steps(dict(self.count(), good=self.get_good()))
        finally:
            QApplication.restoreOverrideCursor()
        self.head.setText(sc.summary(self.steps))
        for n, s in enumerate(self.steps):
            if s["key"] not in self.rows:
                mark, name, text, button, good = QLabel(), QLabel(f"<b>{s['title']}</b>"), QLabel(), QPushButton(), QCheckBox("Good enough")
                text.setWordWrap(True); button.setAutoDefault(False); button.setMinimumWidth(120)
                button.clicked.connect(lambda _=False, k=s["key"]: self.press(k)); good.toggled.connect(lambda on, k=s["key"]: self.call_good(k, on))
                for c, w in enumerate((mark, name, text, button, good)):
                    self.grid.addWidget(w, n, c, Qt.AlignTop if c < 3 else Qt.AlignVCenter)
                self.rows[s["key"]] = (mark, name, text, button, good)
            mark, name, text, button, good = self.rows[s["key"]]
            fine = s["state"] == "done" or s["good"]
            mark.setText("✓" if fine else "○" if s["state"] == "start" else "●"); tone(mark, "ok" if fine else "warn")
            text.setText(s["text"] + (f" About {s['minutes']} min." if s["minutes"] and not fine else "")); text.setEnabled(not fine)
            button.setText(s["button"]); good.blockSignals(True); good.setChecked(s["good"]); good.setVisible(s["state"] != "done" or s["good"]); good.blockSignals(False)

    def press(self, key):
        s = next(x for x in self.steps if x["key"] == key)
        result("Check session", key, "start" if s["state"] == "start" else "go on")
        self.go(key, s["state"] == "start"); self._timer.start()

    def call_good(self, key, on):
        self.set_good(sorted((set(self.get_good()) | {key}) if on else (set(self.get_good()) - {key})))
        result("Check session", key, "good enough" if on else "not good enough yet"); self._timer.start()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "_timer"):
            self._timer.start()   # back from a step: count again


def read_good(db, run_id):
    try:
        return list(json.loads(db.meta_get(sc.KEY.format(run_id)) or "[]"))
    except Exception:
        return []
