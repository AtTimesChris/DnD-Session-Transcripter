"""v2.136: a window that lays itself out more tightly while it is small (a laptop, or half a screen), and as before when it is large again."""
from PySide6.QtCore import QEvent, QObject

WIDE, TALL = 1150, 760   # narrower or lower than this counts as small
MARGIN = 30              # and it must be this much larger again, so dragging an edge does not flicker


class SmallWindow(QObject):
    """Calls change(is it small) when the window crosses the line, first when it is shown."""

    def __init__(self, window, change, wide=WIDE, tall=TALL):
        super().__init__(window)
        self.window, self.change, self.wide, self.tall, self.small = window, change, wide, tall, False
        window.installEventFilter(self)

    def look(self):
        more = MARGIN if self.small else 0
        small = self.window.width() < self.wide + more or self.window.height() < self.tall + more
        if small != self.small:
            self.small = small
            self.change(small)

    def eventFilter(self, obj, event):
        if obj is self.window and event.type() in (QEvent.Resize, QEvent.Show) and self.window.isVisible():
            self.look()
        return False


class Folded:
    """Widgets put away and brought back; one that was hidden already for its own reason stays hidden."""

    def __init__(self, widgets):
        self.widgets, self.away = list(widgets), []

    def fold(self, on):
        if on and not self.away:
            self.away = [w for w in self.widgets if not w.isHidden()]
            for w in self.away:
                w.hide()
        elif not on:
            for w in self.away:
                w.show()
            self.away = []
