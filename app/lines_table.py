"""v2.160: the editor's table of lines. Every cell holds a box of its own (a time, the text), and when such a box gets the focus Qt makes its line the current one
as if it had been clicked once more. With Ctrl held that took a line just chosen off again (Ctrl-click on a row number), and after a shortcut with Ctrl the line
it went to was not the selected one. Here only a click chooses or takes off."""
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QApplication, QTableWidget

_LINE = QItemSelectionModel.SelectionFlag.Rows


class LinesTable(QTableWidget):
    def __init__(self, rows, columns, parent=None):
        super().__init__(rows, columns, parent)
        self._by_number = None   # the row whose number is being clicked: Qt chooses it itself, its box only gets the focus
        self.verticalHeader().sectionPressed.connect(self._number_done)   # comes after Qt's own answer to the click

    def _number_done(self, *_):
        self._by_number = None

    def selectionCommand(self, index, event=None):
        """What Qt does with the selection when this cell becomes the current one. event: the click or key in the table itself, None for anything else."""
        usual = super().selectionCommand(index, event)
        if event is not None or not QApplication.keyboardModifiers() & Qt.ControlModifier or not index.isValid():
            return usual
        box = self.cellWidget(index.row(), index.column()); its_box = box is not None and box is QApplication.focusWidget()
        chosen = self.selectionModel().isRowSelected(index.row(), index.parent())
        if QApplication.mouseButtons() == Qt.NoButton:   # a shortcut, or the program itself: the line it goes to is the selected one
            return QItemSelectionModel.SelectionFlag.NoUpdate if its_box and chosen else QItemSelectionModel.SelectionFlag.ClearAndSelect | _LINE
        if not its_box:
            self._by_number = index.row(); return usual
        return QItemSelectionModel.SelectionFlag.NoUpdate if self._by_number == index.row() else QItemSelectionModel.SelectionFlag.Select | _LINE
