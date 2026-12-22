"""v2.83: a one-line label that ends in … when there is no room, instead of wrapping onto a second line or setting how
narrow the window can go. text() still gives the whole text; put it in the tooltip where it matters."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy, QStyle, QStyleOption


class ElidedLabel(QLabel):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def minimumSizeHint(self):
        return QSize(40, super().minimumSizeHint().height())

    def shown_text(self):
        return self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.contentsRect().width())

    def paintEvent(self, _event):
        painter = QPainter(self); option = QStyleOption(); option.initFrom(self)
        self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)
        self.style().drawItemText(painter, self.contentsRect(), int(self.alignment()), self.palette(), self.isEnabled(),
                                  self.shown_text(), self.foregroundRole())


class SoundNote(ElidedLabel):
    """v2.92: what the player says, shown only when it is worth a look (no sound, a missing file, something being prepared): "ready", "listening" and
    "playing" can be heard, and took a row under the lines."""
    CALM = ("Listening", "Audio ready", "Playing", "Seeking", "Paused")

    def __init__(self, text="", parent=None):
        super().__init__(parent=parent); self.setText(text)

    def setText(self, text):
        super().setText(text); self.setVisible(bool(text) and not str(text).startswith(self.CALM))

    def sizeHint(self):
        hint = super().sizeHint(); hint.setWidth(self.fontMetrics().horizontalAdvance(self.text()) + 12)
        return hint
