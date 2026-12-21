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
