"""v2.150: how long something takes, for every busy window (Qt-free; the window is background.WorkBar).

A busy window says what is being done and under it one line about the time: how long it has been going, and what is left. What is left comes from the
work itself when its text counts ("line 40 of 900", "35%"; a piece of a piece counts too), else from how long the same step took before. "step 2 of 5"
is no measure: steps are not equally long. Nothing is guessed: a step that never ran here shows only how long it has been going."""
import json
import re
import statistics
import time
from pathlib import Path

KEEP, STEPS = 5, 300        # times kept of one step, and steps remembered
_COUNT = re.compile(r"(?<!step )\b(\d+) of (\d+)\b", re.I)
_PERCENT = re.compile(r"\b(\d{1,3})(?:\.\d+)?%")
_OWN = re.compile(r"\b(?:left|remaining)\b", re.I)
_times, _file = {}, None


def remember_in(path):
    """Called by main.py only: tests and tools keep their times to themselves."""
    global _file
    _file = Path(path); _times.clear()
    try:
        _times.update({str(k): [float(x) for x in v][-KEEP:] for k, v in json.loads(_file.read_text(encoding="utf-8")).items()})
    except (OSError, ValueError, TypeError, AttributeError):
        _times.clear()


def took(key, seconds, least=0.5):
    """least: a step of a longer work that short is not kept. A note of its own passes 0: only then is it known that it needs no window."""
    if seconds < least or seconds < 0.5 and usual(key) is not None and usual(key) < 0.5:
        return
    _times[key] = (_times.pop(key, []) + [round(seconds, 1)])[-KEEP:]
    while len(_times) > STEPS:
        _times.pop(next(iter(_times)))
    if _file is not None:
        try:
            _file.write_text(json.dumps(_times), encoding="utf-8")
        except OSError:
            pass


def usual(key):
    """Seconds this step takes here, from the last times; None when it never ran."""
    return statistics.median(_times[key]) if _times.get(key) else None


def length(seconds):
    s = max(1, int(round(seconds)))
    if s < 60:
        return f"{s} s"
    if s < 600:
        return f"{s // 60} min {s % 60 // 5 * 5} s" if s % 60 >= 5 else f"{s // 60} min"
    return f"{round(s / 60)} min" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"


def fraction(text):
    """How much is done according to the text itself, 0 to 1; None when it does not count."""
    at, part, found = 0.0, 1.0, False
    for m in _COUNT.finditer(text):
        n, of = int(m.group(1)), int(m.group(2))
        if 1 <= n <= of:
            at += part * (n - 1) / of; part /= of; found = found or of > 1
    m = _PERCENT.search(text)
    if m and int(m.group(1)) <= 100:
        return at + part * int(m.group(1)) / 100
    return at if found else None


def key_of(text):
    """The step a text belongs to: the same words with other numbers are the same step."""
    return re.sub(r"\d+(?:[.,:]\d+)*", "#", " ".join(text.split()))[:160]


class Pace:
    """say(text) for every new text; line() -> (percent or None, the line about the time)."""

    def __init__(self, key=None, clock=time.monotonic):
        self.clock, self.key, self.began = clock, key, clock()
        self.text, self._step, self._since, self._first, self._done = "", None, self.began, None, None

    def say(self, text, percent=None):
        done, step = fraction(text) if percent is None else percent / 100, self.key or key_of(text)
        if step != self._step:
            if done is None or self._first is None:   # counting goes on through texts that differ only a little
                self._end_step()
            self._step, self._since = step, self.clock()
        if done is None or self._done is not None and done < self._done:
            self._first = None
        if done is not None and self._first is None:
            self._first = (self.clock(), done)
        self.text, self._done = text, done

    def _end_step(self):
        if self._step and self._first is None and not self._step.startswith("Waiting"):
            took(self._step, self.clock() - self._since)

    def end(self, finished=True):
        """finished: the work came to its end by itself; a step that was stopped says nothing about how long it takes."""
        if finished:
            self._end_step()
        self._step = None

    def line(self):
        now = self.clock(); going = f"Busy for {length(now - self.began)}"
        if _OWN.search(self.text):
            return self._percent(), going
        if self._first is not None:
            since, begin = self._first
            if self._done - begin >= 0.01 and now - since >= 2:
                return self._percent(), f"{going} · about {length((now - since) * (1 - self._done) / (self._done - begin))} left"
            return self._percent(), going + (" · working out how long it takes…" if now - since < 15 else "")
        before = usual(self._step) if self._step else None
        if before is None:
            return None, going
        left = before - (now - self._since)
        return None, f"{going} · this step usually takes {length(before)}" + ("" if left > -max(3, before / 4) else ", longer this time")

    def _percent(self):
        return None if self._done is None else max(0, min(99, int(self._done * 100)))
