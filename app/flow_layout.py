"""v2.72: a row of buttons that wraps onto more lines when the window is narrow, so a window's smallest width is its
widest single button instead of the whole row. Used for the editor's playback, filter and tools rows and the roll
finder's top rows. On a wide window it looks like the one-line row it replaces: a widget added with a stretch (the
seek slider) takes the room left over on its line.

It has the few QHBoxLayout calls those rows use (addWidget, insertWidget, addSpacing, addStretch, count, itemAt,
indexOf), so it can stand in for one."""
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QSizePolicy, QSpacerItem, QWidgetItem


class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing=6, line_spacing=4):
        super().__init__(parent)
        self._items, self._stretch = [], {}
        self._h, self._v = spacing, line_spacing
        self.setContentsMargins(0, 0, 0, 0)

    # ---- the QHBoxLayout calls the rows use ----
    def addItem(self, item):
        self._items.append(item)

    def addWidget(self, widget, stretch=0, alignment=None):
        self.addChildWidget(widget)
        item = QWidgetItem(widget)
        self._items.append(item)
        if stretch:
            self._stretch[id(item)] = int(stretch)
        self.invalidate()

    def insertWidget(self, index, widget, stretch=0, alignment=None):
        self.addChildWidget(widget)
        item = QWidgetItem(widget)
        self._items.insert(max(0, min(int(index), len(self._items))), item)
        if stretch:
            self._stretch[id(item)] = int(stretch)
        self.invalidate()

    def addSpacing(self, size):
        self._items.append(QSpacerItem(int(size), 0, QSizePolicy.Fixed, QSizePolicy.Minimum))
        self.invalidate()

    def addStretch(self, stretch=0):
        pass   # a wrapping row is left-aligned already

    def setSpacing(self, spacing):
        self._h = int(spacing); self.invalidate()

    def spacing(self):
        return self._h

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            item = self._items.pop(index)
            self._stretch.pop(id(item), None)
            return item
        return None

    # ---- sizes ----
    def expandingDirections(self):
        return Qt.Orientations(0) if hasattr(Qt, "Orientations") else Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, apply=True)

    def sizeHint(self):
        """One line when there is room for it."""
        m = self.contentsMargins()
        shown = [i for i in self._items if self._shown(i)]
        w = sum(i.sizeHint().width() for i in shown) + self._h * max(0, len(shown) - 1)
        h = max((i.sizeHint().height() for i in shown), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    def minimumSize(self):
        """As narrow as its widest single widget."""
        m = self.contentsMargins()
        w = max((i.minimumSize().width() for i in self._items if self._shown(i)), default=0)
        h = max((i.minimumSize().height() for i in self._items if self._shown(i)), default=0)
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom())

    @staticmethod
    def _shown(item):
        w = item.widget()
        return w is None or not w.isHidden()

    def _width_of(self, item):
        """The width an item takes on a line: its hint, but never under its minimum."""
        return max(item.sizeHint().width(), item.minimumSize().width())

    def _layout(self, rect, apply):
        m = self.contentsMargins()
        left, top, right = rect.x() + m.left(), rect.y() + m.top(), rect.right() - m.right()
        room = max(0, right - left + 1)
        lines, line, used = [], [], 0
        for item in self._items:
            if not self._shown(item):
                continue
            w = min(self._width_of(item), room) if room else self._width_of(item)   # never wider than the window
            if line and used + self._h + w > room:
                title = line.pop() if len(line) > 1 and line[-1][0].widget() is not None and line[-1][0].widget().property("tag") else None
                lines.append(line); line, used = ([title], title[1]) if title else ([], 0)   # v2.89: a title goes along with its first button
            if not line and item.widget() is None:
                continue   # a gap does not start a line
            used += (self._h if line else 0) + w
            line.append((item, w))
        if line:
            lines.append(line)
        y = top
        for line in lines:
            while line and line[-1][0].widget() is None:
                line.pop()   # nor end one
            if not line:
                continue
            spare = room - (sum(w for _i, w in line) + self._h * (len(line) - 1))
            grow = [i for i, _w in line if self._stretch.get(id(i))]
            def tall(item, w):   # a word-wrapped label is as tall as its text at that width
                w = w + (spare if grow and item is grow[0] and spare > 0 else 0)
                return item.heightForWidth(w) if item.hasHeightForWidth() and item.widget() is not None else item.sizeHint().height()
            height = max(tall(i, w) for i, w in line)
            x = left
            for item, w in line:
                if grow and item is grow[0] and spare > 0:
                    w += spare   # the stretching widget (the seek slider) takes what is left on its line
                if apply:
                    h = min(height, tall(item, w - (spare if grow and item is grow[0] and spare > 0 else 0))) if item.widget() is not None else height
                    item.setGeometry(QRect(QPoint(x, y + (height - h) // 2), QSize(w, h)))
                x += w + self._h
            y += height + self._v
        return (y - self._v if lines else y) - rect.y() + m.bottom()
