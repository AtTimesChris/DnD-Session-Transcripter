"""v2.67: a box that folds to its title line (▸ / ▾), with the folded state remembered in window_state.ini.
Used for the editor's lower panels (speaker mapping, Segments, Speakers, Transcript)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout, QWidget, QSizePolicy


class FoldBox(QFrame):
    toggled = Signal(bool)   # True = open

    def __init__(self, title, content, key=None, default_open=True, parent=None):
        super().__init__(parent)
        self.key = key
        self.setFrameShape(QFrame.StyledPanel)
        lay = QVBoxLayout(self); lay.setContentsMargins(4, 2, 4, 4); lay.setSpacing(2)
        # v2.68: a flat button across the whole box (a click anywhere on the title line folds it), text on the left,
        # and the same text colour open or folded (the checked state was dark on a dark theme)
        self.header = QPushButton(); self.header.setCheckable(True); self.header.setFlat(True)
        self.header.setCursor(Qt.PointingHandCursor)
        self.header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.header.setStyleSheet("QPushButton, QPushButton:checked, QPushButton:hover, QPushButton:pressed "
                                  "{ font-weight: 600; border: none; background: transparent; text-align: left; "
                                  "padding: 3px 2px; color: palette(window-text); }")
        self.title = title
        self.content = content
        lay.addWidget(self.header); lay.addWidget(content, 1)
        opened = default_open
        if key:
            from .window_state import get_value
            saved = get_value(f"fold/{key}", None)
            if saved is not None:
                opened = str(saved).lower() == "true"
        self.header.setChecked(opened)
        self.header.toggled.connect(self._toggled)
        self._apply(opened)

    def is_open(self):
        return self.header.isChecked()

    def set_open(self, opened, remember=False):
        if remember:
            self.header.setChecked(opened)   # -> _toggled, saved
        else:
            self.header.blockSignals(True); self.header.setChecked(opened); self.header.blockSignals(False)
            self._apply(opened); self.toggled.emit(opened)

    def set_title(self, title):
        self.title = title
        self._apply(self.is_open())

    def _toggled(self, opened):
        if self.key:
            from .window_state import set_value
            set_value(f"fold/{self.key}", "true" if opened else "false")
        self._apply(opened)
        self.toggled.emit(opened)

    def _apply(self, opened):
        self.header.setText(("▾ " if opened else "▸ ") + self.title)
        self.content.setVisible(opened)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if opened else QSizePolicy.Maximum)
