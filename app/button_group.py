"""v2.89: titled groups of buttons for the editor's rows: tag() is a title in a wrapping row (it stays with the button after
it), segment() a framed group whose title can be the menu with its rarer commands."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel


def tag(text):
    label = QLabel(text); label.setProperty("tag", True); label.setStyleSheet("font-weight:600; color:palette(placeholder-text);")
    label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
    return label


def segment(title, widgets):
    """title: a text, or the menu button that is the title. -> the frame with everything on one line."""
    box = QFrame(); box.setObjectName("segment")
    box.setStyleSheet("QFrame#segment { border: 1px solid palette(mid); border-radius: 5px; }")
    row = QHBoxLayout(box); row.setContentsMargins(5, 3, 5, 3); row.setSpacing(5)
    if isinstance(title, str):
        title = tag(title)
    else:
        font = title.font(); font.setBold(True); title.setFont(font); title.setAutoRaise(True)
    for w in (title, *widgets):
        row.addWidget(w)
    return box
