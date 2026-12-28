"""v2.80.1: the app's d20 icon and its Windows taskbar identity.

The icon is drawn here (no image file in the repository) and written to data\\d20.ico when missing. APP_ID is the
Windows AppUserModelID: the running window and the desktop shortcut (MAKE_SHORTCUT.bat stamps the same ID on it)
share it, so the taskbar groups them and "Pin to taskbar" pins the shortcut, not python.exe.

    python -m app.icon PATH    writes the icon to PATH (used by MAKE_SHORTCUT.bat)"""
import math
import os
import sys

APP_ID = "LocalSessionKeeper.App"


def set_app_id():
    """Tell Windows which app this process is (call before the first window). Does nothing elsewhere."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        return True
    except Exception:
        return False


# v2.92: every working window has its own d20 (colours, sign in the middle), so they are told apart on the taskbar and with Alt+Tab
RED = ("#c0392b", "#6c1a2e")
KINDS = {"TranscriptEditor": (("#2f81f7", "#0b3a82"), "T"), "RollFinderDialog": (("#2da44e", "#0d4a22"), "20"), "PossibleRollsDialog": (("#2da44e", "#0d4a22"), "?"),
         "NameReviewDialog": (("#bf8700", "#5c3d00"), "Aa"), "PointsDialog": (("#8250df", "#3b1a78"), "!"), "RecapDialog": (("#8250df", "#3b1a78"), "R"),
         "QuotesDialog": (("#d4498b", "#6b1740"), "\u201d"), "PeopleWindow": (("#1b8a8f", "#0a4346"), "P"), "TranscriptSearchDialog": (("#6e7781", "#2b3137"), "S"),
         "SessionCheckWindow": (("#2f81f7", "#0b3a82"), "\u2713"), "BackupWindow": (("#6e7781", "#2b3137"), "B")}


def window_icon(name):
    """The icon of a working window, by its class; None for the program's own red one."""
    if name not in KINDS:
        return None
    from PySide6.QtGui import QIcon, QPixmap
    if name not in _made:
        colours, sign = KINDS[name]
        icon = QIcon()
        for size in (16, 24, 32, 48, 64, 256):
            icon.addPixmap(QPixmap.fromImage(_draw(size, colours, sign)))
        _made[name] = icon
    return _made[name]


_made = {}


def _draw(size, colours=RED, sign="20"):
    """A d20 seen face-on: a hexagon with the middle triangle and '20'. -> QImage (needs a QGuiApplication)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPolygonF
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    c, r = size / 2.0, size * 0.47
    hexa = [QPointF(c + r * math.sin(math.radians(60 * k)), c - r * math.cos(math.radians(60 * k))) for k in range(6)]
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(colours[0])); g.setColorAt(1, QColor(colours[1]))
    p.setBrush(QBrush(g)); p.setPen(QPen(QColor("#2b0a12"), max(1.0, size / 40)))
    p.drawPolygon(QPolygonF(hexa))
    ri = r * 0.62   # the middle face: a triangle pointing up
    tri = [QPointF(c + ri * math.sin(math.radians(a)), c + r * 0.06 - ri * math.cos(math.radians(a))) for a in (0, 120, 240)]
    p.setPen(QPen(QColor(255, 255, 255, 150), max(1.0, size / 64)))
    for a, b in ((0, 0), (1, 2), (2, 4)):   # each corner of the triangle to its hexagon corner
        p.drawLine(tri[a], hexa[b])
    for a, b in ((0, 1), (0, 5), (1, 1), (1, 3), (2, 3), (2, 5)):   # the side faces
        p.drawLine(tri[a], hexa[b])
    p.setBrush(QColor(255, 255, 255, 40)); p.drawPolygon(QPolygonF(tri))
    if size >= 24:
        f = QFont("Segoe UI", 1, QFont.Bold); f.setPixelSize(int(size * 0.26)); p.setFont(f)
        p.setPen(QColor("white"))
        from PySide6.QtCore import QRectF
        p.drawText(QRectF(c - ri, c - ri * 0.25, ri * 2, ri * 0.9), Qt.AlignCenter, sign)
    p.end()
    return img


def phone_icon(size=180):
    """v2.123: the program's d20 as a PNG for the phone's Home Screen (which shows a see-through picture on black)."""
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage, QPainter
    img = QImage(size, size, QImage.Format_RGB32); img.fill(QColor("#f4f5f7"))
    d20 = int(size * 0.88); p = QPainter(img); p.drawImage((size - d20) // 2, (size - d20) // 2, _draw(d20)); p.end()
    buf = QBuffer(); buf.open(QIODevice.WriteOnly); img.save(buf, "PNG")
    return bytes(buf.data())


def write_icon(path):
    """Write a multi-size .ico (16-256 px) to path. -> path."""
    from io import BytesIO
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    buf = QBuffer(); buf.open(QIODevice.WriteOnly)
    _draw(256).save(buf, "PNG")
    big = Image.open(BytesIO(bytes(buf.data()))).convert("RGBA")
    big.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


def ensure_icon(data_dir):
    """data_dir\\d20.ico, written when missing. -> its path, or '' when it could not be made."""
    path = os.path.join(data_dir, "d20.ico")
    if not os.path.exists(path):
        try:
            write_icon(path)
        except Exception:
            return ""
    return path


if __name__ == "__main__":
    # Windows' own platform (no window is opened): the off-screen one has no fonts, so the '20' came out as boxes
    from PySide6.QtGui import QGuiApplication
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    print(write_icon(sys.argv[1]))
