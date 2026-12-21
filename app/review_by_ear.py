"""v2.83: which line the review keys belong to while the recording plays (Qt-free).

The keys act on the line being heard. A key takes time to press: right after a line ended it still belongs to that line,
so for REACTION seconds the line just heard keeps the keys. Only lines that were really played count: after a jump (another
line played, the slider dragged) the line before the new place was not heard and gets nothing."""
from bisect import bisect_right

REACTION = 0.5     # seconds of your time (at 2x speed the recording goes on 1 second meanwhile)
JUMP = 0.7         # seconds the position may differ from where playing on would have brought it
LOOK_BACK = 40     # lines looked at before the playhead: longer lines under short ones, lines just ended


def line_at(intervals, starts, seconds, heard_from=0.0, reaction=REACTION):
    """The row the keys belong to with the playhead at `seconds`, or None when nothing was heard yet. intervals: sorted
    [(start, end, row)]; starts: their starts; heard_from: where playing began, without a jump since."""
    near = intervals[max(0, bisect_right(starts, seconds + 0.001) - LOOK_BACK):bisect_right(starts, seconds + 0.001)]
    now = next((x for x in reversed(near) if seconds < x[1]), None)
    ended = [x for x in near if x[1] <= seconds and x[1] - max(x[0], heard_from) >= min(REACTION, x[1] - x[0]) - 0.002 and x[1] > heard_from]
    last = max(ended, key=lambda x: (x[1], x[0]), default=None)
    if now is None:
        return last[2] if last else None
    if last and seconds - last[1] < reaction and (now[0] > seconds - reaction or last[0] >= now[0]):
        return last[2]   # the line now has only just begun, or the one just ended was a short one said over it
    return now[2]


class Ear:
    """Follows the playhead. moved() with every position the player reports; `row` is then the line the keys belong to."""

    def __init__(self):
        self.row, self.heard_from, self._at, self._when, self._keep = None, 0.0, None, 0.0, 0.0

    def forget(self):
        self.__init__()

    def clip_ended(self, clock):
        """Play shown goes on with a line further on: the one that just ended keeps the keys as long as any other."""
        self._keep = clock + REACTION

    def resumed(self, clock):
        """Playing (again) from here on: the time it stood still does not count."""
        self._when = clock

    def moved(self, intervals, starts, seconds, clock, speed=1.0, playing=True):
        """-> True when the row changed. Paused it stays on the line that was paused on, unless the playhead is put elsewhere."""
        on = (clock - self._when) * speed if playing else 0.0
        if self._at is None or not -0.3 <= seconds - self._at <= on + JUMP:
            self.heard_from = seconds
        elif not playing:
            return False
        self._at, self._when, was = seconds, clock, self.row
        if self.row is not None and clock < self._keep:
            return False
        self.row = line_at(intervals, starts, seconds, self.heard_from, REACTION * max(1.0, speed))
        return self.row != was
