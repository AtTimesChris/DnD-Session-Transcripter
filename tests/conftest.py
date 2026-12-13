"""Tests must never write the real settings file (v2.50.2): a main window built on a temporary database saved that
database's campaign into config.json as the last one used."""
import pytest


@pytest.fixture(autouse=True, scope="session")
def _settings_are_not_saved():
    import app.config as cfg
    patch = pytest.MonkeyPatch()
    patch.setattr(cfg, "save_config", lambda config: None)
    yield
    patch.undo()


@pytest.fixture(autouse=True, scope="session")
def _windows_closed_at_the_end():
    """v2.82: tests leave windows open; Python then sometimes crashed while shutting down after every test had passed
    (access violation, about 1 run in 6), which RUN_TESTS.bat reports as a failure. Close and delete them first."""
    yield
    try:
        import gc
        from PySide6.QtCore import QCoreApplication, QEvent, QTimer
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return
        for w in app.topLevelWidgets():
            for t in w.findChildren(QTimer):
                t.stop()
            w.hide(); w.deleteLater()   # not close(): a closing window can ask a question nobody answers
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents(); gc.collect()
    except Exception:
        pass
