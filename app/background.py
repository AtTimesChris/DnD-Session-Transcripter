from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QApplication, QProgressDialog


def run_blocking_in_thread(fn, *args, parent=None, label="Working…"):
    """Run a slow call (network lookup, PDF parse) off the GUI thread.

    The window keeps repainting while a modal busy dialog is shown. Returns the
    function's result or re-raises its exception.
    This is a nested event loop: a window opened meanwhile from a button would hold the result back until it is closed. v2.143: so
    the busy window is really shown after 0.3 s (QProgressDialog kept its own 4 s: setMinimumDuration does not restart its timer when
    the range is 0 to 0), and until then clicks and keys are kept from the program's windows.
    """
    dialog = QProgressDialog(label, "", 0, 0, parent)
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.setCancelButton(None)
    dialog.setMinimumDuration(300)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(fn, *args)
        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(50)
        timer.timeout.connect(lambda: loop.quit() if future.done() else None)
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
        finally:
            timer.stop()
            # v2.68: reset() stops the dialog's own timer; without it, work that finished sooner left the
            # busy window to appear afterwards with nothing to close it
            dialog.reset(); dialog.close(); dialog.deleteLater()
        return future.result()
