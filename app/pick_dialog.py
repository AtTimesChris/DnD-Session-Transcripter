"""v2.121: a list you type into: a few letters, Enter. Used for what kind of roll a row is (W in the roll finder)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QVBoxLayout

from .roll_walk import matches


class PickDialog(QDialog):
    def __init__(self, title, names, current="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title); self.resize(320, 420)
        self.names, self.picked = list(names), None
        lay = QVBoxLayout(self)
        self.box = QLineEdit(); self.box.setPlaceholderText("Type a few letters, then Enter")
        self.list = QListWidget()
        lay.addWidget(QLabel(f"Now: {current}" if current else title)); lay.addWidget(self.box); lay.addWidget(self.list, 1)
        self.box.textChanged.connect(self._fill)
        self.box.returnPressed.connect(self._take)
        self.list.itemActivated.connect(lambda *_: self._take())
        self.list.itemClicked.connect(lambda *_: self._take())
        self.box.installEventFilter(self)
        self._fill(); self.box.setFocus()

    def _fill(self, *_):
        self.list.clear(); self.list.addItems(matches(self.names, self.box.text()))
        if self.list.count():
            self.list.setCurrentRow(0)

    def _take(self):
        item = self.list.currentItem()
        if item is not None and self.picked is None:   # Enter in the list can arrive twice
            self.picked = item.text(); self.accept()

    def eventFilter(self, obj, event):
        if obj is self.box and event.type() == event.Type.KeyPress and event.key() in (Qt.Key_Up, Qt.Key_Down):
            step = 1 if event.key() == Qt.Key_Down else -1
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
            return True
        return super().eventFilter(obj, event)


def pick(title, names, current="", parent=None):
    """The name chosen, or None."""
    dlg = PickDialog(title, names, current, parent)
    return dlg.picked if dlg.exec() == QDialog.Accepted else None
