"""v2.46.1: windows open at the size and place you left them, with their dividers where you dragged them.

Each working window (main window, editor, roll finder, Correct names and the others) calls remember(self) at the end
of building itself: its saved size, position and divider positions are put back before it is shown, and saved again
when it is hidden or closed. Only those windows are watched (no filter on the whole program), so nothing else slows
down. Message boxes and file pickers are left alone.

Stored in data\\window_state.ini (not config.json). Delete that file to go back to the default sizes.
A saved place that is no longer on any screen (a monitor was unplugged) is ignored by Qt, so a window never opens
off screen. Without configure() (tests, scripts) remember() does nothing.
"""
from PySide6.QtCore import QObject, QEvent, QSettings, Qt
from PySide6.QtWidgets import QSplitter


class EnterStays:
    """For a window: `class Mine(EnterStays, QDialog)`. Enter in a box (Find, a filter, a time) never closes it (v2.46): Qt passes an Enter the
    box does not use on to the window, which pressed its default button."""

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.accept(); return
        super().keyPressEvent(event)

_settings = None


def configure(path):
    global _settings
    _settings = QSettings(str(path), QSettings.IniFormat)


def _key(window, key):
    return key or type(window).__name__


def _splitters(window):
    """Splitters inside this window (not inside another window opened from it), in a stable order."""
    return [s for s in window.findChildren(QSplitter) if s.window() is window]


def fit_screen(window, width, height):
    """v2.83: the first size of a window: this big, or as big as the screen has room for (title bar and edges kept on it)."""
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        room = screen.availableGeometry()
        width, height = min(width, room.width() - 16), min(height, room.height() - 40)
    window.resize(width, height)


def restore(window, key=None, layout=None):
    """layout: a number raised when a window is laid out anew; sizes saved under another number are left unused once."""
    if _settings is None: return
    key = _key(window, key)
    try:
        if layout is not None and str(_settings.value(f"{key}/layout", "")) != str(layout):
            return
        geometry = _settings.value(f"{key}/geometry")
        if geometry is not None:
            window.restoreGeometry(geometry)
        splitters = _splitters(window)
        if int(_settings.value(f"{key}/splitter_count", -1)) == len(splitters):   # layout unchanged since it was saved
            for i, splitter in enumerate(splitters):
                state = _settings.value(f"{key}/splitter{i}")
                if state is not None: splitter.restoreState(state)
    except Exception:
        pass   # a size that cannot be put back just means the default size


def save(window, key=None, layout=None):
    if _settings is None: return
    key = _key(window, key)
    try:
        if layout is not None:
            _settings.setValue(f"{key}/layout", str(layout))
        _settings.setValue(f"{key}/geometry", window.saveGeometry())
        splitters = _splitters(window)
        _settings.setValue(f"{key}/splitter_count", len(splitters))
        for i, splitter in enumerate(splitters):
            _settings.setValue(f"{key}/splitter{i}", splitter.saveState())
        _settings.sync()
    except Exception:
        pass


def reset():
    """v2.47 (View → Reset window sizes): forget every saved size, and save none until the program is started again,
    so the windows that are open now do not write their sizes back when they close."""
    global _settings
    if _settings is None: return
    _settings.clear(); _settings.sync()
    _settings = None


class _Keeper(QObject):
    def __init__(self, window, key, layout=None):
        super().__init__(window)
        self.key, self.layout = key, layout

    def eventFilter(self, obj, event):
        # Minimising sends a "spontaneous" hide: not saved, so the normal size is kept.
        if event.type() == QEvent.Hide and not event.spontaneous():
            save(obj, self.key, self.layout)
        return False


def remember(window, key=None, layout=None):
    """Put back this window's saved size and dividers now, and save them whenever it is hidden or closed."""
    if _settings is None: return
    restore(window, key, layout)
    window.installEventFilter(_Keeper(window, key, layout))


def finish(window, layout=None, own=True):
    """The last line of a working window's __init__: its size and place kept, a window of its own (own=False: it stays in front of the one it
    came from, as a window that holds up the rest does), and the yellow note bar at the bottom."""
    remember(window, layout=layout)
    if own:
        separate(window)
    from .notices import attach
    attach(window)


def separate(window):
    """v2.54: a window opened from another one (the editor from the main window, the roll finder from the editor) is
    its own window, not kept above the window it came from. On Windows a window with a parent is "owned": it always
    stays in front of its owner, so clicking the editor left the roll finder on top and the editor could not come to
    the front. Its Qt parent is kept (it still closes with it and reads it); only the always-in-front link is dropped.
    Call before the window is first shown (the link is made when it is shown, and stays dropped afterwards). Each such
    window then has its own button on the taskbar. Modal pop-ups are left alone: they should stay in front."""
    try:
        from .icon import window_icon
        own = window_icon(type(window).__name__)   # v2.92
        if own is not None:
            window.setWindowIcon(own)
    except Exception:
        pass
    try:
        window.winId()   # makes the native window, so it has a handle to change
        handle = window.windowHandle()
        if handle is not None:
            handle.setTransientParent(None)
    except Exception:
        pass


def get_value(key, default=None):
    """v2.65: a small remembered choice (help shown, text size, hidden columns, the last row / line you were on),
    kept in the same window_state.ini in the data folder. Without configure() (tests) the default is returned."""
    if _settings is None:
        return default
    try:
        v = _settings.value(key, default)
        return default if v is None else v
    except Exception:
        return default


def set_value(key, value):
    if _settings is None:
        return
    try:
        _settings.setValue(key, value)
        _settings.sync()
    except Exception:
        pass
