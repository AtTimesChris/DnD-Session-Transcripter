import contextlib
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QEventLoop, QTimer, Qt, Slot
from PySide6.QtWidgets import QApplication, QProgressDialog

from . import busy

_here = threading.local()


class WorkBar(QProgressDialog):
    """v2.150: the one busy window of the program: what it is doing, how long already, and how much is left (busy.Pace). say(text) may come from a
    worker's signal. canceled: only the Stop button, ✕ or Esc; end() closes it without that."""

    def __init__(self, title="", parent=None, text="Preparing…", stop="Stop", key=None):
        super().__init__(text, stop or "", 0, 0, parent)
        if title:
            self.setWindowTitle(title)
        if not stop:
            self.setCancelButton(None)
        self.setAutoClose(False); self.setAutoReset(False); self.setMinimumDuration(0); self.setMinimumWidth(460)
        self.pace, self._stopped = busy.Pace(key), False
        self.canceled.connect(self._was_stopped)
        self._tick = QTimer(self); self._tick.setInterval(1000); self._tick.timeout.connect(self._show); self._tick.start()
        self.say(text)

    def _was_stopped(self):
        self._stopped = True; self._tick.stop()   # it stays away until the work has ended: a new value would show it again

    @Slot(str)
    def say(self, text, percent=None):
        self.pace.say(str(text), percent); self._show()

    def _show(self):
        if self._stopped:
            return
        percent, line = self.pace.line()
        if percent is None:
            if self.maximum():
                self.setRange(0, 0)
        else:
            if self.maximum() != 100:
                self.setRange(0, 100)
            self.setValue(percent)
        self.setLabelText(f"{self.pace.text}\n{line}")

    def end(self, finished=True):
        self._tick.stop(); self.pace.end(finished and not self._stopped)
        self.blockSignals(True)   # closing a progress window counts as Stop; this close is the program's own
        self.reset(); self.close(); self.deleteLater()


def step(text):
    """Said by the work itself, from inside run_blocking_in_thread ("3 of 12: name"): shown in its busy window. Anywhere else it does nothing."""
    say = getattr(_here, "say", None)
    if say is not None:
        say(text)


def run_blocking_in_thread(fn, *args, parent=None, label="Working…"):
    """Run a slow call (network lookup, PDF parse) off the GUI thread.

    The window keeps repainting while a modal busy dialog is shown. Returns the
    function's result or re-raises its exception.
    This is a nested event loop: a window opened meanwhile from a button would hold the result back until it is closed. v2.143: so
    the busy window is really shown after 0.3 s (QProgressDialog kept its own 4 s: setMinimumDuration does not restart its timer when
    the range is 0 to 0), and until then clicks and keys are kept from the program's windows.
    """
    dialog = WorkBar("", parent, label, stop="")
    dialog.setWindowModality(Qt.ApplicationModal)
    said, good = [], False

    def work():
        _here.say = lambda text: said.append(text)
        try:
            return fn(*args)
        finally:
            _here.say = None

    def look():
        if said:
            text = said[-1]; said.clear(); dialog.say(f"{label}\n{text}")
    # work written in Python held the window for 5 ms at every event (Python's own turn): the busy window came 3 seconds late over a long transcript
    turn = sys.getswitchinterval(); sys.setswitchinterval(min(turn, 0.0005))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(work)
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(50)
        timer.timeout.connect(lambda: loop.quit() if future.done() else look())
        timer.start()
        try:
            first = QEventLoop()
            QTimer.singleShot(300, first.quit)
            timer.timeout.connect(lambda: first.quit() if future.done() else None)
            if not future.done():
                first.exec(QEventLoop.ExcludeUserInputEvents)
            if not future.done():
                dialog.show()
                QApplication.processEvents()   # clicks made in those 0.3 s arrive now, when the busy window stops them
                loop.exec()
            good = future.done() and future.exception() is None
        finally:
            timer.stop(); sys.setswitchinterval(turn)
            # v2.68: end() stops the dialog's own timer; without it, work that finished sooner left the
            # busy window to appear afterwards with nothing to close it
            dialog.end(good)
        return future.result()


_notes = []   # the notes of saying() that stand now: {"note", "asked"}


@contextlib.contextmanager
def asking():
    """Around a question that may come up inside saying(): its note and the waiting pointer go away while you answer, and that time is not kept."""
    shown = [n["note"] for n in _notes if n["note"] is not None and n["note"].isVisible()]
    for n in _notes:
        n["asked"] = True; QApplication.restoreOverrideCursor()
    for note in shown:
        note.hide()
    try:
        yield
    finally:
        for _n in _notes:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        for note in shown:
            note.show()


@contextlib.contextmanager
def saying(text, parent=None, key=None, quiet=False):
    """v2.150: for work that has to stay on the window's own thread (building a window): a note with what it is and how long it usually takes. It cannot
    count while that goes on. Not shown for what is known to take less than a second. quiet: nobody is looking (built for the phone, or not shown)."""
    key = key or busy.key_of(text); before = busy.usual(key)
    began, note, mine = time.monotonic(), None, {"note": None, "asked": False}
    QApplication.setOverrideCursor(Qt.WaitCursor); _notes.append(mine)
    good = False
    try:
        if not quiet and (before is None or before >= 1):
            note = QProgressDialog(text + (f"\nThis usually takes {busy.length(before)}." if before else "\nThis can take a few seconds."), "", 0, 0, parent)
            note.setCancelButton(None); note.setWindowModality(Qt.NonModal); note.setAttribute(Qt.WA_ShowWithoutActivating)   # never the active window: closing it would put its parent before the window that was opened meanwhile
            note.setMinimumWidth(460); note.setMinimumDuration(0); mine["note"] = note
            note.show(); QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        began = time.monotonic(); yield; good = True
    finally:
        _notes.remove(mine)
        if good and not mine["asked"]:
            busy.took(key, time.monotonic() - began, least=0)
        if note is not None:
            note.reset(); note.close(); note.deleteLater()
        QApplication.restoreOverrideCursor()
