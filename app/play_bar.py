"""v2.141: the playback bar of the windows that also open without the editor on screen (roll finder, What happened, Suggested ranges).
It works the editor's own player, so there is one sound, one speed and one place in the recording, whichever window you use."""
from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QStyle, QStyleOptionSlider, QWidget

STEP = 5   # seconds back and forward


def clock(ms):
    s = max(0, int(ms or 0)) // 1000
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}"


class _Slider(QSlider):
    """A click goes to that place (Qt moves a page at a time)."""

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.maximum() > 0:
            option = QStyleOptionSlider(); self.initStyleOption(option)
            wide = self.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, self).width()
            at = QStyle.sliderValueFromPosition(0, self.maximum(), int(event.position().x()) - wide // 2, max(1, self.width() - wide))
            self.setValue(at); self.sliderMoved.emit(at)
        super().mousePressEvent(event)


class PlayBar(QWidget):
    """player: the editor's QMediaPlayer; toggle(): play or pause; seek(ms); speed(step) -> the speed now (step 0: only tell); show_editor()."""

    def __init__(self, player, toggle, seek, speed, show_editor, parent=None):
        super().__init__(parent); self.player, self.seek, self.speed = player, seek, speed
        row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(4); self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        def button(text, tip, fn):   # none takes the keys: Space, J, K and the others stay with the list
            b = QPushButton(text); b.setToolTip(tip); b.setAutoDefault(False); b.setFocusPolicy(Qt.NoFocus); b.clicked.connect(lambda _=False: fn()); row.addWidget(b); return b
        self.back = button(f"↶ {STEP} s", f"{STEP} seconds back.", lambda: self._jump(-STEP))
        self.play = button("▶ Play", "Play on from here, or pause.", toggle)
        self.on = button(f"{STEP} s ↷", f"{STEP} seconds on.", lambda: self._jump(STEP))
        self.slider = _Slider(Qt.Horizontal); self.slider.setFocusPolicy(Qt.NoFocus); self.slider.setRange(0, 0); self.slider.setMinimumWidth(80)
        self.slider.setToolTip("The place in the recording. Click or drag to go there."); self.slider.sliderMoved.connect(self.seek); row.addWidget(self.slider, 1)
        self.time = QLabel(); row.addWidget(self.time)
        self.slower = button("−", "Slower.", lambda: self._speed(-1)); self.rate = QLabel(); row.addWidget(self.rate); self.faster = button("+", "Faster.", lambda: self._speed(1))
        for b in (self.slower, self.faster):
            b.setFixedWidth(30)
        self.editor = button("Show the editor", "Brings up the transcript editor of this session: for the whole transcript, and for Ctrl+Z there.", show_editor)
        player.positionChanged.connect(self._moved); player.durationChanged.connect(self._sync); player.playbackStateChanged.connect(self._sync)
        self._sync()

    def _jump(self, seconds):
        top = self.player.duration()
        self.seek(max(0, min(self.player.position() + seconds * 1000, top if top > 0 else 10 ** 9)))

    def _speed(self, step):
        self.speed(step); self._sync()

    def _moved(self, at):
        if self.isVisible():   # a closed window need not follow
            if not self.slider.isSliderDown():
                self.slider.setValue(int(at))
            self.time.setText(f"{clock(at)} / {clock(self.player.duration())}")

    def _sync(self, *_):
        self.slider.setRange(0, max(0, int(self.player.duration() or 0)))
        self.play.setText("⏸ Pause" if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "▶ Play")
        self.rate.setText(f"{self.speed(0):.2f}x"); self._moved(self.player.position())

    def showEvent(self, event):
        super().showEvent(event); self._sync()
