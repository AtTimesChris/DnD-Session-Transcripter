"""v2.46: the mouse wheel never changes a dropdown list (or a number box) by itself.

Qt changes a list's choice when the wheel turns over it, so scrolling down the roll finder changed Pass / fail, Who or
Used on whatever row passed under the pointer. Now the wheel over a closed list scrolls the table or window it is in
instead. Click a list to open it: the wheel and the arrow keys then move the marked choice (v2.50: the wheel used to scroll the
list without moving it), and Enter or a click picks it. Pointing at a choice moves the mark there (v2.50.3).
v2.60: with the pointer over the open list the wheel scrolls the list and the mark stays where it is (until the mouse
moves); with the pointer off the open list the wheel moves the mark, as before.
v2.88: an open list is as wide as its longest choice, whatever the width of the closed one."""
from PySide6.QtCore import QObject, QEvent, Qt
from .activity_watch import WATCHED, seen
from PySide6.QtWidgets import QComboBox, QAbstractSpinBox, QAbstractScrollArea, QApplication, QAbstractItemView, QWidget

# v2.50: the choice under the pointer or the arrow keys in an open list is clearly marked
POPUP_STYLE = ("QComboBox QAbstractItemView { selection-background-color: #2f81f7; selection-color: #ffffff; "
               "outline: 0; }")


def _open_list(obj):
    """The list of an open dropdown, when obj is that list or its viewport, else None."""
    view = obj if isinstance(obj, QAbstractItemView) else (obj.parent() if isinstance(obj.parent(), QAbstractItemView) else None)
    if view is None:
        return None
    win = view.window()
    return view if win is not None and win.inherits("QComboBoxPrivateContainer") else None


def widen(box):
    """v2.88: the open list (box: its window, just before it shows) gets the width of its longest choice, inside the screen."""
    view = box.findChild(QAbstractItemView)
    if view is None or view.model() is None:
        return
    column = getattr(view, "modelColumn", lambda: 0)()
    want = view.sizeHintForColumn(column) + view.verticalScrollBar().sizeHint().width() + 2 * view.frameWidth() + 8
    screen = box.screen().availableGeometry()
    want = min(want, screen.width())
    if want > box.width():
        box.resize(want, box.height())
        if box.x() + want > screen.right():
            box.move(max(screen.left(), screen.right() - want), box.y())


_LOOKED_AT = frozenset({QEvent.MouseMove, QEvent.Show, QEvent.Wheel, QEvent.ToolTip, QEvent.Leave, QEvent.MouseButtonPress} | set(WATCHED))


class WheelGuard(QObject):
    """The one filter that sees every event of the program (v2.149; there were two). Thousands come by with one turn of the wheel over a list full
    of boxes, so what is of no use here goes on at once. `tooltips`: the main window's tooltips.WrappedToolTips, asked from here."""
    _last_pointer = None
    tooltips = None

    def eventFilter(self, obj, event):
        if event.type() not in _LOOKED_AT:
            return False
        return (self.tooltips is not None and self.tooltips.eventFilter(obj, event)) or self._look(obj, event)

    def _look(self, obj, event):
        if event.type() == QEvent.MouseMove:   # v2.50.3: pointing at a choice marks it, and the wheel goes on from there
            view = _open_list(obj)
            if view is not None and obj is view.viewport():
                where = event.globalPosition().toPoint()
                if where == self._last_pointer:
                    return True   # v2.60: only the list scrolled under a still pointer: the mark stays (Qt would move it)
                self._last_pointer = where
                index = view.indexAt(event.position().toPoint())
                if index.isValid() and (view.model().flags(index) & Qt.ItemIsEnabled):
                    view.setCurrentIndex(index)
            return False
        if event.type() == QEvent.Show and isinstance(obj, QWidget) and obj.inherits("QComboBoxPrivateContainer"):
            widen(obj)
        if event.type() != QEvent.Wheel:
            if event.type() in WATCHED:
                seen(obj, event)   # v2.81.1: the activity log; never stops the event
            return False
        view = _open_list(obj)
        if view is None and isinstance(obj, QWidget):   # v2.50.1: the pointer need not be over the open list
            popup = QApplication.activePopupWidget()
            if popup is not None and popup.inherits("QComboBoxPrivateContainer"):
                view = popup.findChild(QAbstractItemView)
        if view is not None:
            vp = view.viewport()
            if vp.rect().contains(vp.mapFromGlobal(event.globalPosition().toPoint())):
                return False   # v2.60: the pointer is over the open list: the wheel scrolls the list (also when Qt
                               # passes it on to the list's scroll bar), the mark stays
        if view is not None:   # v2.50: pointer off the open list: the wheel moves the marked choice, one step per notch
            model = view.model()
            step = -1 if event.angleDelta().y() > 0 else 1
            row = view.currentIndex().row() + step
            while 0 <= row < model.rowCount() and not (model.flags(model.index(row, 0)) & Qt.ItemIsEnabled):
                row += step
            if 0 <= row < model.rowCount():
                view.setCurrentIndex(model.index(row, 0))
                view.scrollTo(model.index(row, 0))
            return True
        if isinstance(obj, QComboBox):
            view = obj.view()
            if view is not None and view.isVisible():
                return False   # the list is open: scroll through it
        elif not isinstance(obj, QAbstractSpinBox) or obj.hasFocus():
            return False       # a number box you clicked into still takes the wheel
        target = obj.parentWidget()
        while target is not None and not isinstance(target, QAbstractScrollArea):
            target = target.parentWidget()
        if target is not None:
            QApplication.sendEvent(target.viewport(), event)
        return True


def install(app):
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    try:
        app.setStyleSheet((app.styleSheet() or "") + "\n" + POPUP_STYLE)
    except Exception:
        pass
    app._wheel_guard = guard   # keep it alive
    return guard
