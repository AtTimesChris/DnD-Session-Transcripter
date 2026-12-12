"""v2.80: text size for the whole app (View → Text size). Kept in window_state.ini ("app/text_size"); 0 = Windows'
own size. Applied to the QApplication font, so every window follows; open windows are updated at once."""
from PySide6.QtWidgets import QApplication

from .window_state import get_value, set_value

MIN_PT, MAX_PT = 7, 20
_base = {"pt": None}


def _system_pt(app):
    if _base["pt"] is None:
        _base["pt"] = app.font().pointSizeF() or 9.0
    return _base["pt"]


def current():
    try:
        return int(float(get_value("app/text_size", 0) or 0))
    except (TypeError, ValueError):
        return 0


def apply(app=None, pt=None):
    """Set the app font to pt points (None: the saved size; 0: Windows' own). -> the size now in use."""
    app = app or QApplication.instance()
    if app is None:
        return 0
    base = _system_pt(app)
    starting = pt is None
    pt = current() if pt is None else int(pt)
    size = float(pt) if pt else base
    from .activity_log import result
    result("Text size at start" if starting else "Text size set", f"{size:g} pt", "yours" if pt else "Windows default")
    f = app.font(); f.setPointSizeF(size); app.setFont(f)   # Qt passes it on to every widget without a font of its own
    return size


def step(delta):
    """Bigger (+1) or smaller (-1); 0 resets to Windows' own size. -> the new size in points."""
    app = QApplication.instance()
    now = (current() or round(_system_pt(app))) if app else 9
    pt = 0 if delta == 0 else max(MIN_PT, min(MAX_PT, now + delta))
    set_value("app/text_size", str(pt))
    return apply(app, pt)
