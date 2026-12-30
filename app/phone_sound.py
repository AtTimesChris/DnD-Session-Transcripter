"""v2.148: the phone as the remote control of the sound: it plays on the PC, in the editor's own player. Part of PhoneDesk (phone_desk).

The phone asks for the place every second while it plays. When it is not heard of for a while (no connection, the page closed) the PC pauses, so
nothing plays on in an empty room; what you start on the PC yourself is left alone."""
import time

from PySide6.QtCore import QTimer
from PySide6.QtMultimedia import QMediaDevices, QMediaPlayer

from .phone_server import Refused

SILENT_FOR = 12.0   # seconds without a word from the phone


class Sound:
    _heard_at = 0.0       # when a phone last asked for anything (set in ask, on the server's thread)
    _playing_for = None   # the editor whose sound the phone started
    _watch = None

    def do_pc_sound(self, run, do="place", a=0, b=None, speed=1):
        """do: "on" (which device would it be), "play" (from a, up to b when given), "on_from_here" (no end any more), "pause", "speed" or "place".
        -> {"at", "playing", "device"}. Only play and on open the session."""
        try:
            a, b, speed = max(0.0, float(a or 0)), None if b is None else float(b), min(2.5, max(0.5, float(speed or 1)))
        except (TypeError, ValueError):
            raise Refused("That could not be read.", 400) from None
        if do not in ("on", "play", "on_from_here", "pause", "speed", "place"):
            raise Refused("That could not be read.", 400)
        ed = self._editor(run) if do in ("on", "play") else next((e for e in self.w._open_editors if e.run["id"] == run), None)
        device = QMediaDevices.defaultAudioOutput().description()
        if ed is None:
            return {"at": 0, "playing": False, "device": device, "gone": True}
        if do in ("on", "play"):
            if not device:
                raise Refused("Windows has no sound output now.")
            if not ed.can_play():
                raise Refused("The recording of this session cannot be played on the PC.")
        if do in ("play", "speed"):
            ed.speed_slider.setValue(round(speed / 0.25))
        if do == "play":
            if self._playing_for is not ed:
                from .activity_log import result
                result("Phone page, sound on the PC", "playing")
            ed.play_from(a, b); self._playing_for = ed; self._watch_it()
            return {"at": a, "playing": True, "device": device}
        if do == "on_from_here":
            ed.segment_stop_ms = None; ed._again = None
        elif do == "pause":
            self.hush_pc(ed)
        return {"at": ed.playing_at(), "playing": ed.is_playing(), "device": device}

    def hush_pc(self, ed=None):
        """Pauses what the phone started (or this editor)."""
        from shiboken6 import isValid
        ed = ed or self._playing_for; self._playing_for = None
        if ed is not None and isValid(ed):
            ed.pause_playing()

    def _watch_it(self):
        if self._watch is None:
            self._watch = QTimer(self); self._watch.setInterval(1000); self._watch.timeout.connect(self._still_there)
        self._watch.start()

    def _still_there(self):
        from shiboken6 import isValid
        ed = self._playing_for
        if ed is None or not isValid(ed) or not ed.is_playing():
            self._playing_for = None; self._watch.stop(); return   # paused, or at its end: what is played after this is yours
        if time.monotonic() - self._heard_at > SILENT_FOR and not self._busy:
            self.hush_pc(); self._watch.stop()
            from .activity_log import result
            result("Phone page, sound on the PC", "paused: the phone was not heard of")
