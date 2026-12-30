"""v2.83: one copy of the program per data folder: two copies would write the same database. A second start brings the open
window to the front and ends.

data\\app.lock says which program holds the folder. Qt takes over a lock whose program is gone (a crash, Task Manager), so
nobody is locked out; a program that is there but does not answer is asked about, not ended. Only main.py uses this: tests
and tools build the main window themselves."""
import hashlib
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

FREE, SHOWN, SILENT = "free", "shown", "silent"


def pipe_name(data_dir):
    """What the open copy of this data folder listens to."""
    return "LocalSessionKeeper-" + hashlib.sha1(str(Path(data_dir).resolve()).casefold().encode("utf-8")).hexdigest()[:16]


class OneCopy:
    def __init__(self, data_dir):
        folder = Path(data_dir).resolve()
        self.name = pipe_name(folder)
        self._lock = QLockFile(str(folder / "app.lock")); self._lock.setStaleLockTime(0)   # by program only, never by age
        self._server, self._show, self._asked = None, None, False
        self._phone, self._phone_asked = None, False   # v2.145: the watcher (phone_door) asks for the phone page

    def claim(self, wait_ms=4000):
        """FREE: this is the only copy (or the folder cannot hold a lock: then there is no guard). SHOWN: another copy is
        open and has come to the front. SILENT: another copy is open but does not answer."""
        if self._lock.tryLock(0) or self._lock.error() != QLockFile.LockFailedError:
            QLocalServer.removeServer(self.name)   # left by a crash
            self._server = QLocalServer(); self._server.setSocketOptions(QLocalServer.UserAccessOption)
            self._server.newConnection.connect(self._called); self._server.listen(self.name)
            return FREE
        if sys.platform == "win32":
            try:   # Windows lets only the program just started put a window in front: pass that on
                import ctypes
                ctypes.windll.user32.AllowSetForegroundWindow(-1)
            except Exception:
                pass
        s = QLocalSocket(); s.connectToServer(self.name)
        if not s.waitForConnected(wait_ms):
            return SILENT
        s.write(b"show"); s.flush()
        return SHOWN if s.waitForReadyRead(wait_ms) else SILENT

    def on_show(self, fn):
        """fn(): bring the window to the front. A start that came while this one was still opening is answered now."""
        self._show = fn
        if self._asked:
            self._asked = False; fn()

    def on_phone(self, fn):
        """fn(): switch the phone page on. The watcher asks again until it is, so a call that came too early is only kept."""
        self._phone = fn
        if self._phone_asked:
            self._phone_asked = False; fn()

    def _called(self):
        s = self._server.nextPendingConnection()
        if s is None:
            return
        s.disconnected.connect(s.deleteLater)
        s.readyRead.connect(lambda: self._said(s))
        if s.bytesAvailable():
            self._said(s)

    def _said(self, s):
        word = bytes(s.readAll())
        if not word:
            return
        s.write(b"ok"); s.flush()
        if word.startswith(b"phone"):
            if self._phone is None:
                self._phone_asked = True
            else:
                self._phone()
        elif self._show is None:
            self._asked = True
        else:
            self._show()

    def release(self):
        if self._server is not None:
            self._server.close(); self._server = None
        self._lock.unlock()


def to_front(window):
    """The window, or the question open over it, in front of the other programs."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from .activity_log import result
    window.setWindowState((window.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive); window.show()
    top = QApplication.activeModalWidget() or window
    top.raise_(); top.activateWindow()
    result("Second start", "the open window came to the front")
