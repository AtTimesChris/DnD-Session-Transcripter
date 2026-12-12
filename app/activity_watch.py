"""v2.81.1: logs windows, buttons, menu items, shortcuts, tabs, dropdown choices and message boxes (see activity_log)."""
from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QShortcut
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QComboBox, QDialog, QMainWindow, QMenu, QMessageBox, QRadioButton, QTabBar

from .activity_log import clean, result

WATCHED = {QEvent.Show, QEvent.Hide, QEvent.MouseButtonRelease, QEvent.KeyPress, QEvent.KeyRelease, QEvent.Shortcut}
_open = []


def window_name(widget):
    w = widget.window() if widget is not None else None
    if w is None:
        return "?"
    title = clean(w.windowTitle(), 60)
    return type(w).__name__ + (f" ({title})" if title else "")


def _button_name(b):
    return clean(b.text() or b.accessibleName() or b.toolTip() or b.objectName() or type(b).__name__, 60)


def _window(obj, opened):
    if isinstance(obj, QMessageBox):
        if opened:
            kind = {QMessageBox.Warning: "warning", QMessageBox.Critical: "problem", QMessageBox.Question: "question"}.get(obj.icon(), "message")
            result("Message", kind, obj.windowTitle(), obj.text())
        else:
            b = obj.clickedButton()
            result("Message answered", obj.windowTitle(), _button_name(b) if b is not None else "closed")
    elif opened:
        result("Window opened", window_name(obj))
    else:
        result("Window closed", window_name(obj), *(["accepted"] if isinstance(obj, QDialog) and obj.result() else []))


def _chosen(combo, before):
    try:
        if combo.currentIndex() != before:
            result("Chosen", window_name(combo), clean(combo.currentText(), 60))
    except RuntimeError:
        pass   # the row was rebuilt by the choice: its own result line says what was saved


def _menu_item(action):
    if action is not None and action.isEnabled() and not action.isSeparator() and action.menu() is None:
        result("Menu", action.text())


def seen(obj, event):
    """Called for every event; only the few kinds in WATCHED do anything. Never changes or stops an event."""
    kind = event.type()
    if kind not in WATCHED:
        return
    try:
        if kind in (QEvent.Show, QEvent.Hide):
            if isinstance(obj, (QDialog, QMainWindow)):
                if obj.isWindow() and not event.spontaneous():   # minimising is "spontaneous"
                    _window(obj, kind == QEvent.Show)
            elif obj.isWidgetType() and obj.inherits("QComboBoxPrivateContainer"):
                combo = obj.parent()
                if isinstance(combo, QComboBox):
                    if kind == QEvent.Show:
                        _open[:] = [combo, combo.currentIndex()]   # one list can be open at a time
                    elif _open:
                        was, before = _open
                        _open.clear()
                        QTimer.singleShot(0, lambda: _chosen(was, before))   # the choice is set after the list closes
        elif kind == QEvent.Shortcut:
            if isinstance(obj, QAction):
                result("Shortcut", event.key().toString(), obj.text())
            elif isinstance(obj, QShortcut):
                result("Shortcut", event.key().toString())
        elif kind == QEvent.KeyPress:
            if isinstance(obj, QMenu) and event.key() in (Qt.Key_Return, Qt.Key_Enter):
                _menu_item(obj.activeAction())
        elif isinstance(obj, QAbstractButton):   # released (mouse or Space) while held down: this is the click
            if obj.isDown() and (kind == QEvent.MouseButtonRelease or event.key() == Qt.Key_Space):
                if isinstance(obj, (QCheckBox, QRadioButton)) or obj.isCheckable():
                    on = isinstance(obj, QRadioButton) or not obj.isChecked()
                    result("Ticked" if on else "Unticked", window_name(obj), _button_name(obj))
                else:
                    result("Clicked", window_name(obj), _button_name(obj))
        elif kind == QEvent.MouseButtonRelease:
            if isinstance(obj, QMenu):
                _menu_item(obj.actionAt(event.position().toPoint()))
            elif isinstance(obj, QTabBar):
                result("Tab", window_name(obj), obj.tabText(obj.currentIndex()))
    except Exception:
        pass
