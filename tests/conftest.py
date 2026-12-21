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
def _no_copies_in_the_real_backups():
    """v2.83: a main window without a backups folder of its own put a copy of the test database into the real one, where only the
    newest 3 are kept and a new copy waits 12 hours: it took the place of a copy of the real data."""
    from pathlib import Path
    import app.run_checks as checks
    real, make = Path(__file__).resolve().parents[1] / "backups", checks.copy_before_run
    patch = pytest.MonkeyPatch()
    patch.setattr(checks, "copy_before_run", lambda db, folder, *a, **k: (None, []) if Path(folder).resolve() == real else make(db, folder, *a, **k))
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


@pytest.fixture(autouse=True)
def _keys_let_go():
    """v2.83: a test that sends Shift+Tab as an event left Shift held down for Qt, so in later tests selecting a row did nothing."""
    yield
    import sys
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance()
    if isinstance(app, QApplication) and app.keyboardModifiers() != Qt.NoModifier:
        from PySide6.QtTest import QTest
        w = QWidget(); QTest.keyRelease(w, Qt.Key_Shift); w.deleteLater()
