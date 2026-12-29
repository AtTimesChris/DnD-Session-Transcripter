"""v2.142: a list to choose from inside a table cell. The dark Windows style draws it partly see-through, and the cell's own words showed
through it: solid() gives it a ground of its own. Every delegate that opens a list in a cell uses it."""
from PySide6.QtGui import QPalette


def solid(box):
    ground = box.parentWidget().palette().color(QPalette.Base) if box.parentWidget() is not None else box.palette().color(QPalette.Base)
    under = box.palette().color(QPalette.Window); a = ground.alphaF()   # the base colour can itself be see-through: laid over the window's
    for part in ("Red", "Green", "Blue"):
        getattr(ground, f"set{part}")(round(getattr(ground, part.lower())() * a + getattr(under, part.lower())() * (1 - a)))
    ground.setAlpha(255)
    own = QPalette(box.palette()); own.setColor(QPalette.Window, ground); box.setPalette(own)
    box.setBackgroundRole(QPalette.Window); box.setAutoFillBackground(True)
    return box
