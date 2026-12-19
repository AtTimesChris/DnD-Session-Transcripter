"""v2.83: people talking over each other (Qt-free). Speaker identification hears where two voices go at once; those stretches
are kept per recording, so lines in them can be shown (Show: Talked over) and Match voices can be more careful there."""
from bisect import bisect_left

MOSTLY = 0.30        # a line is "talked over" when this much of it has a second voice; on Reviewed sessions its words are wrong
                     # about half as often again as elsewhere and its speaker nearly twice as often
TOGETHER = 0.3       # seconds two lines must share to be at the same moment
NOT_SAME = 0.85      # two lines at the same moment were of two people in 130 of 149 cases


def tidy(spans):
    """[(start, end)] in seconds, in order, the ones that touch made one."""
    out = []
    for a, b in sorted((float(x[0]), float(x[1])) for x in spans or ()):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in out]


def from_frames(two, step, first=0.0):
    """[(start, end)] of the runs of True in `two`, one value every `step` seconds."""
    out, begin = [], None
    for i, v in enumerate(list(two) + [False]):
        if v and begin is None:
            begin = i
        elif not v and begin is not None:
            out.append((first + begin * step, first + i * step)); begin = None
    return tidy(out)


def share(spans, start, end):
    """How much of start to end has two voices at once, 0 to 1 (spans as tidy gives them)."""
    if not spans or end <= start:
        return 0.0
    i, both = max(0, bisect_left(spans, (start, start)) - 1), 0.0
    while i < len(spans) and spans[i][0] < end:
        both += max(0.0, min(end, spans[i][1]) - max(start, spans[i][0])); i += 1
    return both / (end - start)


def not_the_same(chances, places, known=()):
    """Two lines at the same moment are hardly ever one person. chances: rows of numbers (a column per person), places:
    their (start, end) in seconds; known: [((start, end), column)] of lines whose speaker is sure (Reviewed). What speaks
    for a person in one line then speaks against them in the line beside it. -> new rows, each adding up to 1."""
    import numpy as np
    chances = np.asarray(chances, dtype=float)
    out = chances.copy()
    every = [(a, b, i, None) for i, (a, b) in enumerate(places)] + [(a, b, None, col) for (a, b), col in known]
    every.sort(key=lambda x: (x[0], x[1]))
    going = []
    for a, b, i, col in every:
        going = [g for g in going if g[1] - a >= TOGETHER]
        for _a2, b2, j, col2 in going:
            if min(b, b2) - a < TOGETHER:
                continue
            for me, other, sure in ((i, j, col2), (j, i, col)):
                if me is None:
                    continue
                if sure is None:
                    out[me] *= 1 - NOT_SAME * chances[other]
                else:
                    out[me][sure] *= 1 - NOT_SAME
        going.append((a, b, i, col))
    return out / out.sum(axis=1, keepdims=True)
